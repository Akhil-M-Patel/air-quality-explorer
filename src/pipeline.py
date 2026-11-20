"""
End-to-End Data Engineering Pipeline Orchestrator
Coordinates Ingestion -> Standardization -> Validation -> Weather Integration ->
Aggregation -> Threshold Exceedance Detection -> Idempotent Database Persistence.
"""

import time
import uuid
from typing import Dict, Any, List, Optional, Tuple
from datetime import datetime, date, timedelta
import pandas as pd
from dotenv import load_dotenv

from src.utils import get_logger, load_config
from src.db import db_manager
from src.ingest import IngestionEngine
from src.standardize import Standardizer
from src.validate import DataValidator
from src.join_weather import WeatherIntegrator
from src.aggregate import AggregatorEngine

load_dotenv()
logger = get_logger("pipeline")


class PipelineOrchestrator:
    """
    Production-grade ETL pipeline orchestrator with transaction control,
    data quality gates, audit logging, and dual-engine persistence.
    """

    def __init__(self, config_dict: Optional[Dict[str, Any]] = None):
        self.config = config_dict or load_config()
        self.ingest_engine = IngestionEngine(self.config)
        self.standardizer = Standardizer(self.config)
        self.validator = DataValidator(self.config)
        self.weather_integrator = WeatherIntegrator(self.config)
        self.aggregator = AggregatorEngine(self.config)

    def run_pipeline(
        self,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        stations_to_run: Optional[List[str]] = None,
        raw_aq_records: Optional[List[Dict[str, Any]]] = None,
        raw_weather_records: Optional[List[Dict[str, Any]]] = None,
        use_spark: bool = False
    ) -> Dict[str, Any]:
        """
        Executes the entire end-to-end data pipeline.
        Can ingest from live APIs or process provided/synthetic data payloads.
        """
        batch_id = str(uuid.uuid4())
        start_time = datetime.utcnow()
        logger.info(f"========== Starting Pipeline Execution [Batch ID: {batch_id}] ==========")

        log_entry = {
            "log_id": str(uuid.uuid4()),
            "batch_id": batch_id,
            "source_name": "OpenAQ+Open-Meteo",
            "start_time": start_time,
            "status": "IN_PROGRESS",
            "records_fetched": 0,
            "records_standardized": 0,
            "records_validated": 0,
            "records_persisted": 0,
            "records_rejected": 0,
        }

        try:
            # 0. Ensure schema migrations and stations metadata exist
            db_manager.execute_schema_migration()
            stations_cfg = self.config.get("stations", [])
            stations_df = pd.DataFrame(stations_cfg)
            if not stations_df.empty:
                stations_df = stations_df.rename(columns={"id": "station_id", "name": "station_name"})
                # Fill missing columns for schema alignment
                for c in ["city", "state", "country", "latitude", "longitude", "elevation_m", "location_type", "associated_weather_station", "installation_date", "dominant_sources"]:
                    if c not in stations_df.columns:
                        stations_df[c] = None
                db_manager.upsert_stations(stations_df)

            # -------------------------------------------------------------
            # STAGE 1: INGESTION
            # -------------------------------------------------------------
            if raw_aq_records is None:
                logger.info("Attempting ingestion from OpenAQ API...")
                aq_records, raw_aq_payload_id = self.ingest_engine.fetch_openaq_measurements(
                    city="Pune", start_date=start_date, end_date=end_date
                )
            else:
                aq_records = raw_aq_records
                raw_aq_payload_id = db_manager.store_raw_payload("raw_air_quality", {"records": aq_records})

            if raw_weather_records is None:
                # Fetch weather for representative coordinates in Pune
                logger.info("Attempting ingestion from Open-Meteo Weather API...")
                w_start = start_date or (datetime.utcnow() - timedelta(days=7)).strftime("%Y-%m-%d")
                w_end = end_date or datetime.utcnow().strftime("%Y-%m-%d")
                weather_records, raw_w_payload_id = self.ingest_engine.fetch_open_meteo_weather(
                    latitude=18.5204, longitude=73.8567, start_date=w_start, end_date=w_end
                )
            else:
                weather_records = raw_weather_records
                raw_w_payload_id = db_manager.store_raw_payload("raw_weather", {"records": weather_records})

            log_entry["records_fetched"] = len(aq_records) + len(weather_records)

            # Convert to DataFrames
            raw_aq_df = pd.DataFrame(aq_records)
            raw_weather_df = pd.DataFrame(weather_records)

            if raw_aq_df.empty:
                logger.warning("No air quality records available for processing. Aborting pipeline turn.")
                log_entry["status"] = "FAILED"
                log_entry["error_message"] = "No air quality records ingested"
                db_manager.log_ingestion_event(log_entry)
                return {"status": "FAILED", "batch_id": batch_id, "error": "No air quality records ingested"}

            # Filter stations if requested
            if stations_to_run and "station_id" in raw_aq_df.columns:
                raw_aq_df = raw_aq_df[raw_aq_df["station_id"].isin(stations_to_run)]

            # -------------------------------------------------------------
            # STAGE 2: STANDARDIZATION
            # -------------------------------------------------------------
            logger.info("Stage 2: Standardizing pollutant names, units, and timestamps...")
            standardized_aq_df = self.standardizer.standardize_dataframe(raw_aq_df)
            log_entry["records_standardized"] = len(standardized_aq_df)

            # Standardize Weather observations
            if not raw_weather_df.empty:
                raw_weather_df["weather_id"] = [
                    f"W_{str(r.get('latitude'))[:5]}_{str(r.get('longitude'))[:5]}_{pd.to_datetime(r.get('timestamp_utc')).strftime('%Y%m%d%H%M')}"
                    for _, r in raw_weather_df.iterrows()
                ]
                raw_weather_df["weather_station_id"] = "Open-Meteo-Pune-Central"
                raw_weather_df["timestamp_utc"] = pd.to_datetime(raw_weather_df["timestamp_utc"])
                # Persist raw weather observations to PostgreSQL/SQLite
                weather_conflict_cols = ["weather_station_id", "timestamp_utc"]
                db_manager.upsert_dataframe(raw_weather_df, "weather_observations", weather_conflict_cols)

            # -------------------------------------------------------------
            # STAGE 3: DATA VALIDATION & QUALITY AUDIT
            # -------------------------------------------------------------
            logger.info("Stage 3: Validating physical plausibility, continuity, and sensor states...")
            validated_df, dq_audit = self.validator.validate_dataframe(standardized_aq_df)
            log_entry["records_validated"] = len(validated_df)
            log_entry["records_rejected"] = dq_audit.get("out_of_range_count", 0) + dq_audit.get("invalid_timestamp_count", 0)

            # -------------------------------------------------------------
            # STAGE 4: WEATHER INTEGRATION (SPATIOTEMPORAL MATCHING)
            # -------------------------------------------------------------
            logger.info("Stage 4: Executing spatiotemporal matching with meteorological observations...")
            matched_aq_df, unmatched_records_df, weather_match_stats = self.weather_integrator.match_observations(
                validated_df, raw_weather_df
            )

            # Persist unmatched records
            if not unmatched_records_df.empty:
                db_manager.upsert_dataframe(unmatched_records_df, "unmatched_records", ["unmatched_id"])

            # -------------------------------------------------------------
            # STAGE 5: AGGREGATIONS & EXCEEDANCES
            # -------------------------------------------------------------
            logger.info("Stage 5: Computing hourly and daily summaries with 18/24h completeness rule...")
            hourly_summary_df = self.aggregator.compute_hourly_summary(matched_aq_df)
            daily_summary_df = self.aggregator.compute_daily_summary(hourly_summary_df)

            # Exceedances against NAAQS and WHO 2021
            exceedances_df, exceedance_stats = self.aggregator.calculate_exceedances(daily_summary_df)

            # -------------------------------------------------------------
            # STAGE 6: IDEMPOTENT RELATIONAL PERSISTENCE
            # -------------------------------------------------------------
            logger.info("Stage 6: Writing cleaned, validated, and aggregated datasets to Data Warehouse...")

            # 1. Validated readings
            db_manager.upsert_dataframe(
                validated_df[["reading_id", "station_id", "timestamp_utc", "timestamp_local", "pollutant",
                              "raw_value", "raw_unit", "standardized_value", "standardized_unit", "quality_flag",
                              "flag_reason", "source_name", "source_payload_id"]],
                "validated_readings",
                ["reading_id"]
            )

            # 2. Hourly Summary
            if not hourly_summary_df.empty:
                db_manager.upsert_dataframe(hourly_summary_df, "hourly_summary", ["hourly_summary_id"])

            # 3. Daily Summary
            if not daily_summary_df.empty:
                db_manager.upsert_dataframe(daily_summary_df, "daily_summary", ["daily_summary_id"])

            # 4. Exceedances
            if not exceedances_df.empty:
                db_manager.upsert_dataframe(exceedances_df, "exceedances", ["exceedance_id"])

            # 5. Data Quality Report
            min_ts = pd.to_datetime(validated_df["timestamp_utc"].min())
            max_ts = pd.to_datetime(validated_df["timestamp_utc"].max())
            dq_report_record = {
                "report_id": str(uuid.uuid4()),
                "batch_id": batch_id,
                "period_start": min_ts,
                "period_end": max_ts,
                "station_id": "ALL_STATIONS",
                "total_records": dq_audit["total_records"],
                "valid_records": dq_audit["valid_records"],
                "valid_pct": dq_audit["valid_pct"],
                "out_of_range_count": dq_audit["out_of_range_count"],
                "missing_value_count": dq_audit["missing_value_count"],
                "duplicate_count": dq_audit["duplicate_count"],
                "invalid_timestamp_count": dq_audit["invalid_timestamp_count"],
                "missing_interval_count": dq_audit["missing_interval_count"],
                "stuck_sensor_count": dq_audit["stuck_sensor_count"],
                "weather_match_attempted": weather_match_stats["total_air_quality_records"],
                "weather_match_successful": weather_match_stats["successfully_matched"],
                "weather_match_rate_pct": weather_match_stats["match_rate_pct"],
            }
            db_manager.upsert_dataframe(pd.DataFrame([dq_report_record]), "data_quality_reports", ["report_id"])

            end_time = datetime.utcnow()
            duration_sec = (end_time - start_time).total_seconds()

            log_entry["status"] = "SUCCESS"
            log_entry["end_time"] = end_time
            log_entry["records_persisted"] = len(validated_df) + len(hourly_summary_df) + len(daily_summary_df)
            log_entry["execution_duration_sec"] = round(duration_sec, 2)
            db_manager.log_ingestion_event(log_entry)

            logger.info(f"========== Pipeline Completed Successfully in {duration_sec:.2f}s [Batch: {batch_id}] ==========")

            return {
                "status": "SUCCESS",
                "batch_id": batch_id,
                "duration_seconds": round(duration_sec, 2),
                "records_fetched": log_entry["records_fetched"],
                "validated_records": len(validated_df),
                "hourly_aggregates": len(hourly_summary_df),
                "daily_aggregates": len(daily_summary_df),
                "exceedance_records": len(exceedances_df),
                "data_quality_audit": dq_audit,
                "weather_matching": weather_match_stats
            }

        except Exception as e:
            logger.error(f"Pipeline execution failed: {e}", exc_info=True)
            log_entry["status"] = "FAILED"
            log_entry["end_time"] = datetime.utcnow()
            log_entry["error_message"] = str(e)
            db_manager.log_ingestion_event(log_entry)
            return {"status": "FAILED", "batch_id": batch_id, "error": str(e)}
