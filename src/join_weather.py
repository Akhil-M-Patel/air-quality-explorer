"""
Weather Integration Module (Stage 4)
Performs spatiotemporal matching between air quality monitoring stations
and meteorological observations using Haversine distance and temporal tolerance.
Separates matched records from unmatched records with audit reasons.
"""

import uuid
from typing import Dict, Any, List, Optional, Tuple
from datetime import datetime, timedelta
import pandas as pd
import numpy as np

from src.utils import get_logger, load_config, calculate_haversine_distance

logger = get_logger("join_weather")


class WeatherIntegrator:
    """
    Integrates weather parameters with air quality observations based on:
    - Max allowable spatial distance (default: 15 km)
    - Max allowable temporal delta (default: ±30 minutes)
    """

    def __init__(self, config_dict: Optional[Dict[str, Any]] = None):
        self.config = config_dict or load_config()
        self.match_cfg = self.config.get("weather_matching", {})
        self.max_distance_km = float(self.match_cfg.get("max_distance_km", 15.0))
        self.max_time_delta_min = int(self.match_cfg.get("max_time_delta_minutes", 30))
        
        # Load station coordinates lookup
        stations_list = self.config.get("stations", [])
        self.station_coords = {
            s["id"]: (float(s["latitude"]), float(s["longitude"]))
            for s in stations_list if "latitude" in s and "longitude" in s
        }

    def match_observations(
        self,
        aq_df: pd.DataFrame,
        weather_df: pd.DataFrame
    ) -> Tuple[pd.DataFrame, pd.DataFrame, Dict[str, Any]]:
        """
        Matches air quality records with weather observations using Haversine distance
        and temporal proximity.

        Returns:
            - matched_df: AQ DataFrame enriched with weather columns, distance, and match flag.
            - unmatched_df: Table of rejected records with explicit rejection reasons.
            - stats: Summary dictionary of matching metrics.
        """
        if aq_df.empty:
            return pd.DataFrame(), pd.DataFrame(), {"total": 0, "matched": 0, "unmatched": 0, "match_rate_pct": 0.0}

        if weather_df.empty:
            logger.warning("Weather observation dataset is empty. All air quality records marked as unmatched.")
            unmatched_records = []
            for _, row in aq_df.iterrows():
                unmatched_records.append({
                    "unmatched_id": str(uuid.uuid4()),
                    "record_type": "AIR_QUALITY_WITHOUT_WEATHER",
                    "station_id": row.get("station_id"),
                    "timestamp_utc": row.get("timestamp_utc"),
                    "latitude": self.station_coords.get(row.get("station_id"), (None, None))[0],
                    "longitude": self.station_coords.get(row.get("station_id"), (None, None))[1],
                    "closest_distance_km": None,
                    "closest_time_diff_minutes": None,
                    "rejection_reason": "No weather observations available in repository"
                })
            unmatched_df = pd.DataFrame(unmatched_records)
            aq_df_copy = aq_df.copy()
            aq_df_copy["weather_matched"] = False
            aq_df_copy["weather_distance_km"] = None
            return aq_df_copy, unmatched_df, {"total": len(aq_df), "matched": 0, "unmatched": len(aq_df), "match_rate_pct": 0.0}

        aq_df = aq_df.copy()
        weather_df = weather_df.copy()

        # Ensure datetime types
        aq_df["timestamp_utc"] = pd.to_datetime(aq_df["timestamp_utc"])
        weather_df["timestamp_utc"] = pd.to_datetime(weather_df["timestamp_utc"])

        # Populate AQ station coordinates if missing
        if "latitude" not in aq_df.columns or aq_df["latitude"].isna().all():
            aq_df["latitude"] = aq_df["station_id"].map(lambda sid: self.station_coords.get(sid, (np.nan, np.nan))[0])
            aq_df["longitude"] = aq_df["station_id"].map(lambda sid: self.station_coords.get(sid, (np.nan, np.nan))[1])

        # Prepare weather lookup indices by timestamp hour for rapid candidate filtering
        weather_df["match_key"] = weather_df["timestamp_utc"].dt.floor("1h")
        aq_df["match_key"] = aq_df["timestamp_utc"].dt.floor("1h")

        weather_records_by_hour = {}
        for key, group in weather_df.groupby("match_key"):
            weather_records_by_hour[key] = group.to_dict(orient="records")

        matched_rows = []
        unmatched_rows = []

        # Weather columns to add
        weather_cols = [
            "temperature_c", "relative_humidity_pct", "wind_speed_mps",
            "wind_direction_deg", "surface_pressure_hpa", "precipitation_mm"
        ]

        for _, aq_row in aq_df.iterrows():
            aq_time = aq_row["timestamp_utc"]
            aq_lat = aq_row["latitude"]
            aq_lon = aq_row["longitude"]
            station_id = aq_row["station_id"]

            if pd.isna(aq_lat) or pd.isna(aq_lon):
                # Try fallback lookup from station_coords
                coords = self.station_coords.get(station_id)
                if coords:
                    aq_lat, aq_lon = coords
                else:
                    unmatched_rows.append({
                        "unmatched_id": str(uuid.uuid4()),
                        "record_type": "AIR_QUALITY_WITHOUT_WEATHER",
                        "station_id": station_id,
                        "timestamp_utc": aq_time,
                        "latitude": None,
                        "longitude": None,
                        "closest_distance_km": None,
                        "closest_time_diff_minutes": None,
                        "rejection_reason": f"Station {station_id} has no registered geospatial coordinates"
                    })
                    row_dict = aq_row.to_dict()
                    for col in weather_cols:
                        row_dict[col] = None
                    row_dict["weather_matched"] = False
                    row_dict["weather_distance_km"] = None
                    matched_rows.append(row_dict)
                    continue

            # Candidate temporal keys (current hour, previous hour, next hour)
            cur_hour = aq_time.floor("1h")
            candidate_keys = [cur_hour - pd.Timedelta(hours=1), cur_hour, cur_hour + pd.Timedelta(hours=1)]
            
            candidates = []
            for k in candidate_keys:
                if k in weather_records_by_hour:
                    candidates.extend(weather_records_by_hour[k])

            if not candidates:
                unmatched_rows.append({
                    "unmatched_id": str(uuid.uuid4()),
                    "record_type": "AIR_QUALITY_WITHOUT_WEATHER",
                    "station_id": station_id,
                    "timestamp_utc": aq_time,
                    "latitude": aq_lat,
                    "longitude": aq_lon,
                    "closest_distance_km": None,
                    "closest_time_diff_minutes": None,
                    "rejection_reason": "No weather observation within ±60 minutes"
                })
                row_dict = aq_row.to_dict()
                for col in weather_cols:
                    row_dict[col] = None
                row_dict["weather_matched"] = False
                row_dict["weather_distance_km"] = None
                matched_rows.append(row_dict)
                continue

            # Evaluate candidates with temporal priority first
            best_cand = None
            min_dist = float("inf")
            best_time_diff = float("inf")
            rejection_reason = None

            # 1. Filter candidates within max time delta
            time_valid_candidates = []
            for cand in candidates:
                w_time = cand["timestamp_utc"]
                time_diff_min = abs((aq_time - w_time).total_seconds()) / 60.0
                if time_diff_min <= self.max_time_delta_min:
                    w_lat = cand["latitude"]
                    w_lon = cand["longitude"]
                    dist_km = calculate_haversine_distance(aq_lat, aq_lon, w_lat, w_lon)
                    time_valid_candidates.append((dist_km, time_diff_min, cand))

            if time_valid_candidates:
                # Sort by distance primarily, then time difference
                time_valid_candidates.sort(key=lambda x: (x[0], x[1]))
                best_dist, best_time, best_cand = time_valid_candidates[0]
                min_dist = best_dist
                best_time_diff = best_time

                if min_dist > self.max_distance_km:
                    rejection_reason = f"Closest weather station distance ({min_dist:.2f} km) exceeds maximum limit ({self.max_distance_km:.1f} km)"
            else:
                # Find closest candidate for diagnostic logging
                closest_cand = min(
                    candidates,
                    key=lambda c: abs((aq_time - c["timestamp_utc"]).total_seconds())
                )
                best_time_diff = abs((aq_time - closest_cand["timestamp_utc"]).total_seconds()) / 60.0
                min_dist = calculate_haversine_distance(aq_lat, aq_lon, closest_cand["latitude"], closest_cand["longitude"])
                rejection_reason = f"Closest weather observation time delta ({best_time_diff:.1f} min) exceeds limit (±{self.max_time_delta_min} min)"

            row_dict = aq_row.to_dict()
            if rejection_reason is None and best_cand is not None:
                # Successful match!
                for col in weather_cols:
                    row_dict[col] = best_cand.get(col)
                row_dict["weather_matched"] = True
                row_dict["weather_distance_km"] = round(min_dist, 2)
            else:
                for col in weather_cols:
                    row_dict[col] = None
                row_dict["weather_matched"] = False
                row_dict["weather_distance_km"] = round(min_dist, 2) if min_dist != float("inf") else None
                unmatched_rows.append({
                    "unmatched_id": str(uuid.uuid4()),
                    "record_type": "AIR_QUALITY_WITHOUT_WEATHER",
                    "station_id": station_id,
                    "timestamp_utc": aq_time,
                    "latitude": aq_lat,
                    "longitude": aq_lon,
                    "closest_distance_km": round(min_dist, 2) if min_dist != float("inf") else None,
                    "closest_time_diff_minutes": round(best_time_diff, 1) if best_time_diff != float("inf") else None,
                    "rejection_reason": rejection_reason
                })

            matched_rows.append(row_dict)

        result_df = pd.DataFrame(matched_rows)
        unmatched_df = pd.DataFrame(unmatched_rows)

        total_cnt = len(aq_df)
        matched_cnt = int(result_df["weather_matched"].sum())
        unmatched_cnt = len(unmatched_df)
        match_rate = round((matched_cnt / total_cnt * 100.0), 2) if total_cnt > 0 else 0.0

        stats = {
            "total_air_quality_records": total_cnt,
            "successfully_matched": matched_cnt,
            "unmatched_records": unmatched_cnt,
            "match_rate_pct": match_rate,
            "max_distance_km_threshold": self.max_distance_km,
            "max_time_delta_min_threshold": self.max_time_delta_min
        }

        logger.info(f"Weather Integration: {matched_cnt}/{total_cnt} matched ({match_rate}%). Unmatched={unmatched_cnt}")
        return result_df, unmatched_df, stats
