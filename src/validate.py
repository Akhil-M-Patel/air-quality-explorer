import uuid
from typing import Dict, Any, Optional, Tuple
from datetime import datetime, timedelta, timezone
import pandas as pd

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

    @staticmethod
    def _is_registered_openaq_station(station_id: Any, source_name: Any) -> bool:
        """Accept station IDs created from an authenticated OpenAQ v3 location response."""
        return (
            str(source_name).strip().lower() == "openaq v3"
            and str(station_id).strip().upper().startswith("OPENAQ-")
        )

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
        if (
            station_id
            and self.valid_station_ids
            and station_id not in self.valid_station_ids
            and not self._is_registered_openaq_station(station_id, record.get("source_name"))
        ):
            return "UNEXPECTED_STATION", f"Station ID '{station_id}' not in recognized station registry"

        # 2. Timestamp validity
        if not timestamp_utc or pd.isna(timestamp_utc):
            return "INVALID_TIMESTAMP", "Timestamp is null or unparseable"
        
        # Check future timestamp (allow 10m clock drift)
        now_utc = datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(minutes=10)
        if isinstance(timestamp_utc, str):
            try:
                parsed_ts = pd.to_datetime(timestamp_utc, utc=True)
                py_ts = parsed_ts.tz_localize(None).to_pydatetime()
            except Exception:
                return "INVALID_TIMESTAMP", "Timestamp is null or unparseable"
        elif isinstance(timestamp_utc, pd.Timestamp):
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
        if df.empty or "timestamp_utc" not in df.columns or "station_id" not in df.columns or "pollutant" not in df.columns:
            return pd.DataFrame()

        df = df.copy()
        if not pd.api.types.is_datetime64_any_dtype(df["timestamp_utc"]):
            df["timestamp_utc"] = pd.to_datetime(df["timestamp_utc"], utc=True, errors="coerce").dt.tz_localize(None)

        df = df[df["timestamp_utc"].notna()]
        if df.empty:
            return pd.DataFrame()

        missing_dfs = []
        for (st, pol), st_pol_df in df.groupby(["station_id", "pollutant"]):
            min_t = st_pol_df["timestamp_utc"].min()
            max_t = st_pol_df["timestamp_utc"].max()
            if pd.isna(min_t) or pd.isna(max_t) or min_t == max_t:
                continue

            expected_range = pd.date_range(start=min_t, end=max_t, freq=expected_freq)
            actual_times = pd.DatetimeIndex(st_pol_df["timestamp_utc"].unique())
            missing_times = expected_range.difference(actual_times)
            if len(missing_times) > 0:
                missing_group = pd.DataFrame({
                    "reading_id": [f"{st}_{mt.strftime('%Y%m%d%H%M')}_{pol}_missing" for mt in missing_times],
                    "station_id": st,
                    "timestamp_utc": missing_times,
                    "timestamp_local": missing_times + pd.Timedelta(hours=5, minutes=30),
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
                missing_dfs.append(missing_group)

        if missing_dfs:
            return pd.concat(missing_dfs, ignore_index=True)
        return pd.DataFrame()

    def validate_dataframe(self, df: pd.DataFrame, include_missing_intervals: bool = True) -> Tuple[pd.DataFrame, Dict[str, Any]]:
        """
        Executes full validation suite on standardized DataFrame using vectorized operations:
        - Row-level constraint checks (vectorized boolean masks)
        - Duplicate detection
        - Stuck sensor detection
        - Missing interval synthesis
        - Generates summary quality audit statistics.
        """
        if df.empty:
            return pd.DataFrame(), {"total_records": 0, "valid_records": 0, "valid_pct": 0.0}

        df = df.copy()
        n_rows = len(df)
        flags = pd.Series(["VALID"] * n_rows, index=df.index, dtype=object)
        reasons = pd.Series([None] * n_rows, index=df.index, dtype=object)

        # 0. Duplicate detection (flag duplicate entries)
        is_dup = df.duplicated(subset=["station_id", "timestamp_utc", "pollutant"], keep="first")
        flags.loc[is_dup] = "DUPLICATE"
        reasons.loc[is_dup] = "Duplicate station-timestamp-pollutant observation"
        unresolved = ~is_dup

        # 1. Unexpected station
        if self.valid_station_ids and "station_id" in df.columns:
            openaq_mask = (
                df["station_id"].astype(str).str.upper().str.startswith("OPENAQ-")
                & df.get("source_name", pd.Series("", index=df.index)).astype(str).str.lower().eq("openaq v3")
            )
            unexp_mask = (
                unresolved
                & df["station_id"].notna()
                & (~df["station_id"].isin(self.valid_station_ids))
                & (~openaq_mask)
            )
            if unexp_mask.any():
                flags.loc[unexp_mask] = "UNEXPECTED_STATION"
                reasons.loc[unexp_mask] = df.loc[unexp_mask, "station_id"].map(
                    lambda sid: f"Station ID '{sid}' not in recognized station registry"
                )
                unresolved = unresolved & (~unexp_mask)

        # 2. Timestamp validity
        if "timestamp_utc" in df.columns:
            df["timestamp_utc"] = pd.to_datetime(df["timestamp_utc"], utc=True, errors="coerce").dt.tz_localize(None)
            ts_series = df["timestamp_utc"]
            null_ts_mask = unresolved & ts_series.isna()
            if null_ts_mask.any():
                flags.loc[null_ts_mask] = "INVALID_TIMESTAMP"
                reasons.loc[null_ts_mask] = "Timestamp is null or unparseable"
                unresolved = unresolved & (~null_ts_mask)

            now_utc = datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(minutes=10)
            future_mask = unresolved & (ts_series > now_utc)
            if future_mask.any():
                flags.loc[future_mask] = "INVALID_TIMESTAMP"
                reasons.loc[future_mask] = ts_series.loc[future_mask].map(
                    lambda t: f"Observation timestamp {t} is in the future"
                )
                unresolved = unresolved & (~future_mask)

            old_mask = unresolved & (ts_series.dt.year < 2000)
            if old_mask.any():
                flags.loc[old_mask] = "INVALID_TIMESTAMP"
                reasons.loc[old_mask] = ts_series.loc[old_mask].map(
                    lambda t: f"Timestamp year {t.year} precedes modern monitoring era"
                )
                unresolved = unresolved & (~old_mask)

        # 3. Missing Value
        val_series = df["standardized_value"] if "standardized_value" in df.columns else pd.Series([None] * n_rows, index=df.index)
        val_numeric = pd.to_numeric(val_series, errors="coerce")
        null_val_mask = unresolved & (val_series.isna() | val_numeric.isna())
        if null_val_mask.any():
            flags.loc[null_val_mask] = "MISSING_VALUE"
            reasons.loc[null_val_mask] = "Concentration measurement is null or NaN"
            unresolved = unresolved & (~null_val_mask)

        # 4. Negative values (< 0.0)
        neg_mask = unresolved & (val_numeric < 0.0)
        if neg_mask.any():
            flags.loc[neg_mask] = "OUT_OF_RANGE"
            reasons.loc[neg_mask] = val_numeric.loc[neg_mask].map(
                lambda v: f"Negative concentration ({v} < 0.0)"
            )
            unresolved = unresolved & (~neg_mask)

        # 5. Out of range per pollutant bounds
        if "pollutant" in df.columns:
            for pol, bounds in self.ranges.items():
                min_b = bounds.get("min", 0.0)
                max_b = bounds.get("max", 1000.0)
                bound_mask = unresolved & (df["pollutant"] == pol) & ((val_numeric < min_b) | (val_numeric > max_b))
                if bound_mask.any():
                    flags.loc[bound_mask] = "OUT_OF_RANGE"
                    reasons.loc[bound_mask] = val_numeric.loc[bound_mask].map(
                        lambda v, p=pol, mb=min_b, xb=max_b: f"Value {v} exceeds physical bounds [{mb}, {xb}] for {p}"
                    )
                    unresolved = unresolved & (~bound_mask)

            # Default bounds check for pollutants not explicitly configured in self.ranges
            unreg_mask = unresolved & (~df["pollutant"].isin(self.ranges.keys()))
            if unreg_mask.any():
                default_min = 0.0
                default_max = 1000.0
                out_unreg = unreg_mask & ((val_numeric < default_min) | (val_numeric > default_max))
                if out_unreg.any():
                    flags.loc[out_unreg] = "OUT_OF_RANGE"
                    reasons.loc[out_unreg] = [
                        f"Value {v} exceeds physical bounds [{default_min}, {default_max}] for {p}"
                        for v, p in zip(val_numeric.loc[out_unreg], df.loc[out_unreg, "pollutant"])
                    ]
                    unresolved = unresolved & (~out_unreg)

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
            "generated_at": datetime.now(timezone.utc).isoformat()
        }

        logger.info(f"Data Quality Audit Completed: {valid_cnt}/{total} valid ({valid_pct}%). Flags: "
                    f"Out-of-range={out_of_range}, Missing={missing_val}, Stuck={stuck_cnt}, Dups={duplicates}")

        return df, audit_summary
