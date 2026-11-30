import uuid
from typing import Dict, Any, Optional, Tuple, Union
import pandas as pd
import numpy as np

from src.utils import get_logger, load_config

logger = get_logger("join_weather")


def _vectorized_haversine(
    lat1: Union[float, np.ndarray],
    lon1: Union[float, np.ndarray],
    lat2: Union[float, np.ndarray],
    lon2: Union[float, np.ndarray]
) -> np.ndarray:
    """Calculates Haversine distance in km using vectorized NumPy operations."""
    R = 6371.0
    phi1 = np.radians(lat1)
    phi2 = np.radians(lat2)
    delta_phi = np.radians(lat2 - lat1)
    delta_lambda = np.radians(lon2 - lon1)
    a = np.sin(delta_phi / 2.0) ** 2 + np.cos(phi1) * np.cos(phi2) * (np.sin(delta_lambda / 2.0) ** 2)
    a = np.clip(a, 0.0, 1.0)
    return 2.0 * R * np.arctan2(np.sqrt(a), np.sqrt(1.0 - a))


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

        weather_cols = [
            "temperature_c", "relative_humidity_pct", "wind_speed_mps",
            "wind_direction_deg", "surface_pressure_hpa", "precipitation_mm"
        ]

        if weather_df.empty:
            logger.warning("Weather observation dataset is empty. All air quality records marked as unmatched.")
            lats = aq_df["station_id"].map(lambda sid: self.station_coords.get(sid, (np.nan, np.nan))[0])
            lons = aq_df["station_id"].map(lambda sid: self.station_coords.get(sid, (np.nan, np.nan))[1])
            actual_lats = aq_df["latitude"] if "latitude" in aq_df.columns else lats
            actual_lons = aq_df["longitude"] if "longitude" in aq_df.columns else lons
            unmatched_df = pd.DataFrame({
                "unmatched_id": [str(uuid.uuid4()) for _ in range(len(aq_df))],
                "record_type": "AIR_QUALITY_WITHOUT_WEATHER",
                "station_id": aq_df["station_id"].values,
                "timestamp_utc": aq_df["timestamp_utc"].values,
                "latitude": actual_lats.fillna(lats).values,
                "longitude": actual_lons.fillna(lons).values,
                "closest_distance_km": None,
                "closest_time_diff_minutes": None,
                "rejection_reason": "No weather observations available in repository"
            })
            aq_df_copy = aq_df.copy()
            for col in weather_cols:
                aq_df_copy[col] = None
            aq_df_copy["weather_matched"] = False
            aq_df_copy["weather_distance_km"] = None
            return aq_df_copy, unmatched_df, {"total": len(aq_df), "matched": 0, "unmatched": len(aq_df), "match_rate_pct": 0.0}

        aq_df = aq_df.copy()
        weather_df = weather_df.copy()

        # Ensure datetime types
        aq_df["timestamp_utc"] = pd.to_datetime(aq_df["timestamp_utc"])
        weather_df["timestamp_utc"] = pd.to_datetime(weather_df["timestamp_utc"])

        # Populate AQ station coordinates if missing
        if "latitude" not in aq_df.columns:
            aq_df["latitude"] = np.nan
        if "longitude" not in aq_df.columns:
            aq_df["longitude"] = np.nan

        default_lats = aq_df["station_id"].map(lambda sid: self.station_coords.get(sid, (np.nan, np.nan))[0])
        default_lons = aq_df["station_id"].map(lambda sid: self.station_coords.get(sid, (np.nan, np.nan))[1])
        aq_df["latitude"] = aq_df["latitude"].fillna(default_lats)
        aq_df["longitude"] = aq_df["longitude"].fillna(default_lons)

        # Optimize spatial-temporal matching across unique (station_id, timestamp_utc)
        sorted_aq = aq_df.sort_values(by=["station_id", "timestamp_utc", "latitude"], na_position="last")
        unique_aq = sorted_aq.drop_duplicates(subset=["station_id", "timestamp_utc"])[["station_id", "timestamp_utc", "latitude", "longitude"]].copy()

        w_times_ns = weather_df["timestamp_utc"].values.astype("datetime64[ns]")
        w_lats = weather_df["latitude"].values.astype(float)
        w_lons = weather_df["longitude"].values.astype(float)

        match_records = []
        for _, urow in unique_aq.iterrows():
            st_id = urow["station_id"]
            aq_time = urow["timestamp_utc"]
            aq_lat = urow["latitude"]
            aq_lon = urow["longitude"]

            res = {
                "station_id": st_id,
                "timestamp_utc": aq_time,
                "weather_matched": False,
                "weather_distance_km": None,
                "_closest_distance_km": None,
                "_closest_time_diff_min": None,
                "_rejection_reason": None,
            }
            for col in weather_cols:
                res[col] = None

            if pd.isna(aq_lat) or pd.isna(aq_lon):
                coords = self.station_coords.get(st_id)
                if coords:
                    aq_lat, aq_lon = coords
                else:
                    res["_rejection_reason"] = f"Station {st_id} has no registered geospatial coordinates"
                    match_records.append(res)
                    continue

            # Vectorized candidate temporal search within allowable temporal window
            aq_time_ns = np.datetime64(aq_time, "ns")
            diff_sec = np.abs((w_times_ns - aq_time_ns).astype("timedelta64[s]").astype(float))
            max_window_sec = max(3600.0, self.max_time_delta_min * 60.0)
            cand_mask = diff_sec <= max_window_sec

            if not np.any(cand_mask):
                res["_rejection_reason"] = f"No weather observation within ±{int(max_window_sec / 60)} minutes"
                match_records.append(res)
                continue

            cand_indices = np.where(cand_mask)[0]
            cand_diff_min = diff_sec[cand_indices] / 60.0
            cand_w_lats = w_lats[cand_indices]
            cand_w_lons = w_lons[cand_indices]

            cand_dists = _vectorized_haversine(aq_lat, aq_lon, cand_w_lats, cand_w_lons)

            # Evaluate candidates within allowable temporal tolerance (max_time_delta_min)
            valid_time_mask = cand_diff_min <= self.max_time_delta_min
            if np.any(valid_time_mask):
                valid_idx = cand_indices[valid_time_mask]
                valid_dists = cand_dists[valid_time_mask]
                valid_times = cand_diff_min[valid_time_mask]

                # Sort by distance primarily, then temporal delta
                sort_order = np.lexsort((valid_times, valid_dists))
                best_pos = sort_order[0]
                best_w_idx = valid_idx[best_pos]
                best_dist = float(valid_dists[best_pos])
                best_time = float(valid_times[best_pos])

                if best_dist > self.max_distance_km:
                    res["_rejection_reason"] = f"Closest weather station distance ({best_dist:.2f} km) exceeds maximum limit ({self.max_distance_km:.1f} km)"
                    res["weather_distance_km"] = round(best_dist, 2)
                    res["_closest_distance_km"] = round(best_dist, 2)
                    res["_closest_time_diff_min"] = round(best_time, 1)
                else:
                    # Successful match
                    best_w_row = weather_df.iloc[best_w_idx]
                    for col in weather_cols:
                        res[col] = best_w_row.get(col)
                    res["weather_matched"] = True
                    res["weather_distance_km"] = round(best_dist, 2)
                    res["_closest_distance_km"] = round(best_dist, 2)
                    res["_closest_time_diff_min"] = round(best_time, 1)
            else:
                # No candidate within 30 min; find closest in time for audit reason
                closest_pos = np.argmin(cand_diff_min)
                closest_time = float(cand_diff_min[closest_pos])
                closest_dist = float(cand_dists[closest_pos])
                res["_rejection_reason"] = f"Closest weather observation time delta ({closest_time:.1f} min) exceeds limit (±{self.max_time_delta_min} min)"
                res["weather_distance_km"] = round(closest_dist, 2) if closest_dist != float("inf") else None
                res["_closest_distance_km"] = round(closest_dist, 2) if closest_dist != float("inf") else None
                res["_closest_time_diff_min"] = round(closest_time, 1)

            match_records.append(res)

        match_df = pd.DataFrame(match_records)

        # Merge matching results back onto original aq_df
        # Drop existing weather columns in aq_df if any to avoid duplication
        cols_to_drop = [c for c in weather_cols + ["weather_matched", "weather_distance_km"] if c in aq_df.columns]
        if cols_to_drop:
            aq_df = aq_df.drop(columns=cols_to_drop)

        result_df = aq_df.merge(
            match_df,
            on=["station_id", "timestamp_utc"],
            how="left"
        )

        unmatched_mask = ~result_df["weather_matched"]
        unmatched_sub = result_df[unmatched_mask]

        if not unmatched_sub.empty:
            unmatched_df = pd.DataFrame({
                "unmatched_id": [str(uuid.uuid4()) for _ in range(len(unmatched_sub))],
                "record_type": "AIR_QUALITY_WITHOUT_WEATHER",
                "station_id": unmatched_sub["station_id"].values,
                "timestamp_utc": unmatched_sub["timestamp_utc"].values,
                "latitude": unmatched_sub["latitude"].values,
                "longitude": unmatched_sub["longitude"].values,
                "closest_distance_km": unmatched_sub["_closest_distance_km"].values,
                "closest_time_diff_minutes": unmatched_sub["_closest_time_diff_min"].values,
                "rejection_reason": unmatched_sub["_rejection_reason"].values
            })
        else:
            unmatched_df = pd.DataFrame(columns=[
                "unmatched_id", "record_type", "station_id", "timestamp_utc",
                "latitude", "longitude", "closest_distance_km", "closest_time_diff_minutes",
                "rejection_reason"
            ])

        # Clean internal audit columns from result_df
        result_df = result_df.drop(columns=["_closest_distance_km", "_closest_time_diff_min", "_rejection_reason"], errors="ignore")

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
