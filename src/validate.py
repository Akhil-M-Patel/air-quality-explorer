"""
Data Validation and Quality Assurance Module (Stage 3)
Applies configurable physical plausibility constraints, negative checks,
stuck sensor detection, and interval continuity checks without silently dropping data.
"""

import uuid
from typing import Dict, Any, List, Optional, Tuple
from datetime import datetime, timedelta, timezone
import pandas as pd
import numpy as np

from src.utils import get_logger, load_config

logger = get_logger("validate")


class DataValidator:
    """
    Validates air quality measurements against configurable physical bounds,
    temporal continuity, and sensor operational rules.
    """

    def __init__(self, config_dict: Optional[Dict[str, Any]] = None):
        self.config = config_dict or load_config()
        self.ranges = self.config.get("valid_ranges", {})
        self.completeness_cfg = self.config.get("completeness", {})
        self.stuck_consecutive_hours = self.completeness_cfg.get("stuck_sensor_consecutive_hours", 6)
        valid_stations = self.config.get("stations", [])
        self.valid_station_ids = {s["id"] for s in valid_stations}

    def validate_reading_record(self, record: Dict[str, Any]) -> Tuple[str, Optional[str]]:
        """
        Validates an individual measurement record.
        Returns (quality_flag, flag_reason).
        Flags:
        - VALID
        - MISSING_VALUE
        - OUT_OF_RANGE
        - INVALID_TIMESTAMP
        - UNEXPECTED_STATION
        """
        station_id = record.get("station_id")
        timestamp_utc = record.get("timestamp_utc")
        pollutant = record.get("pollutant")
        val = record.get("standardized_value")

        # 1. Unexpected station
        if station_id and self.valid_station_ids and station_id not in self.valid_station_ids:
            return "UNEXPECTED_STATION", f"Station ID '{station_id}' not in recognized station registry"

        # 2. Timestamp validity
        if not timestamp_utc or pd.isna(timestamp_utc):
            return "INVALID_TIMESTAMP", "Timestamp is null or unparseable"
        
        # Check future timestamp (allow 10m clock drift)
        now_utc = datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(minutes=10)
        if isinstance(timestamp_utc, pd.Timestamp):
            py_ts = timestamp_utc.tz_localize(None).to_pydatetime() if timestamp_utc.tzinfo else timestamp_utc.to_pydatetime()
        elif hasattr(timestamp_utc, "tzinfo") and timestamp_utc.tzinfo is not None:
            py_ts = timestamp_utc.astimezone(timezone.utc).replace(tzinfo=None)
        else:
            py_ts = timestamp_utc

        if py_ts > now_utc:
            return "INVALID_TIMESTAMP", f"Observation timestamp {py_ts} is in the future"

        # Check unreasonably old timestamps (< year 2000)
        if py_ts.year < 2000:
            return "INVALID_TIMESTAMP", f"Timestamp year {py_ts.year} precedes modern monitoring era"

        # 3. Missing Value
        if val is None or pd.isna(val):
            return "MISSING_VALUE", "Concentration measurement is null or NaN"

        # 4. Negative values and out of range
        bounds = self.ranges.get(pollutant, {})
        min_bound = bounds.get("min", 0.0)
        max_bound = bounds.get("max", 1000.0)

        if val < 0.0:
            return "OUT_OF_RANGE", f"Negative concentration ({val} < 0.0)"
        if val < min_bound or val > max_bound:
            return "OUT_OF_RANGE", f"Value {val} exceeds physical bounds [{min_bound}, {max_bound}] for {pollutant}"

        return "VALID", None

    def detect_stuck_sensor_values(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Flags sensor flatlines / stuck values where reading remains invariant
        for >= stuck_consecutive_hours consecutively for the same station & pollutant.
        """
        if df.empty or "standardized_value" not in df.columns:
            return df

        df = df.sort_values(by=["station_id", "pollutant", "timestamp_utc"]).copy()
        
        # Calculate group changes
        is_same_val = (
            (df["station_id"] == df["station_id"].shift(1)) &
            (df["pollutant"] == df["pollutant"].shift(1)) &
            (df["standardized_value"] == df["standardized_value"].shift(1)) &
            (df["standardized_value"].notna())
        )
        
        # Run-length cumulative count
        consecutive_streak = (~is_same_val).cumsum()
        streak_lengths = df.groupby(consecutive_streak)["standardized_value"].transform("count")

        stuck_mask = (streak_lengths >= self.stuck_consecutive_hours) & (df["quality_flag"] == "VALID")
        df.loc[stuck_mask, "quality_flag"] = "STUCK_VALUE"
        df.loc[stuck_mask, "flag_reason"] = f"Invariant reading across >= {self.stuck_consecutive_hours} consecutive hours"

        return df

    def detect_missing_intervals(
        self,
        df: pd.DataFrame,
        expected_freq: str = "1h"
    ) -> pd.DataFrame:
        """
        Detects missing hourly measurement gaps between min and max observed timestamps
        for each station and pollutant, producing explicit MISSING_INTERVAL records.
        """
        if df.empty or "timestamp_utc" not in df.columns:
            return pd.DataFrame()

        missing_records = []
        stations = df["station_id"].dropna().unique()
        pollutants = df["pollutant"].dropna().unique()

        for st in stations:
            st_df = df[df["station_id"] == st]
            for pol in pollutants:
                st_pol_df = st_df[st_df["pollutant"] == pol]
                if st_pol_df.empty:
                    continue
                
                min_t = st_pol_df["timestamp_utc"].min()
                max_t = st_pol_df["timestamp_utc"].max()

                # Generate full expected range
                expected_range = pd.date_range(start=min_t, end=max_t, freq=expected_freq)
                actual_times = set(st_pol_df["timestamp_utc"])

                missing_times = [t for t in expected_range if t not in actual_times]
                for mt in missing_times:
                    rec_id = f"{st}_{mt.strftime('%Y%m%d%H%M')}_{pol}_missing"
                    missing_records.append({
                        "reading_id": rec_id,
                        "station_id": st,
                        "timestamp_utc": mt,
                        "timestamp_local": mt + pd.Timedelta(hours=5, minutes=30),
                        "pollutant": pol,
                        "raw_value": None,
                        "raw_unit": "µg/m³" if pol != "co" else "mg/m³",
                        "standardized_value": None,
                        "standardized_unit": "µg/m³" if pol != "co" else "mg/m³",
                        "quality_flag": "MISSING_INTERVAL",
                        "flag_reason": "Expected continuous hourly reading was missing from source station",
                        "source_name": "PipelineAudit",
                        "source_payload_id": None
                    })

        return pd.DataFrame(missing_records)

    def validate_dataframe(self, df: pd.DataFrame, include_missing_intervals: bool = True) -> Tuple[pd.DataFrame, Dict[str, Any]]:
        """
        Executes full validation suite on standardized DataFrame:
        - Row-level constraint checks
        - Duplicate detection
        - Stuck sensor detection
        - Missing interval synthesis
        - Generates summary quality audit statistics.
        """
        if df.empty:
            return pd.DataFrame(), {"total_records": 0, "valid_records": 0, "valid_pct": 0.0}

        df = df.copy()

        # Duplicate detection (flag duplicate entries)
        is_dup = df.duplicated(subset=["station_id", "timestamp_utc", "pollutant"], keep="first")
        
        flags = []
        reasons = []

        for idx, row in df.iterrows():
            if is_dup.loc[idx]:
                flags.append("DUPLICATE")
                reasons.append("Duplicate station-timestamp-pollutant observation")
            else:
                flag, reason = self.validate_reading_record(row)
                flags.append(flag)
                reasons.append(reason)

        df["quality_flag"] = flags
        df["flag_reason"] = reasons

        # Stuck sensor / flatline detection on valid records
        df = self.detect_stuck_sensor_values(df)

        # Detect missing intervals
        if include_missing_intervals:
            missing_df = self.detect_missing_intervals(df)
            if not missing_df.empty:
                df = pd.concat([df, missing_df], ignore_index=True)

        # Generate data quality audit metrics
        total = len(df)
        valid_cnt = int((df["quality_flag"] == "VALID").sum())
        out_of_range = int((df["quality_flag"] == "OUT_OF_RANGE").sum())
        missing_val = int((df["quality_flag"] == "MISSING_VALUE").sum())
        duplicates = int((df["quality_flag"] == "DUPLICATE").sum())
        invalid_ts = int((df["quality_flag"] == "INVALID_TIMESTAMP").sum())
        missing_intervals = int((df["quality_flag"] == "MISSING_INTERVAL").sum())
        stuck_cnt = int((df["quality_flag"] == "STUCK_VALUE").sum())

        valid_pct = round((valid_cnt / total * 100.0), 2) if total > 0 else 0.0

        audit_summary = {
            "batch_id": str(uuid.uuid4()),
            "total_records": total,
            "valid_records": valid_cnt,
            "valid_pct": valid_pct,
            "out_of_range_count": out_of_range,
            "missing_value_count": missing_val,
            "duplicate_count": duplicates,
            "invalid_timestamp_count": invalid_ts,
            "missing_interval_count": missing_intervals,
            "stuck_sensor_count": stuck_cnt,
            "generated_at": datetime.utcnow().isoformat()
        }

        logger.info(f"Data Quality Audit Completed: {valid_cnt}/{total} valid ({valid_pct}%). Flags: "
                    f"Out-of-range={out_of_range}, Missing={missing_val}, Stuck={stuck_cnt}, Dups={duplicates}")

        return df, audit_summary
