import math
from typing import Dict, Any, Optional, Tuple, List
import pandas as pd
import numpy as np

from src.utils import get_logger, load_config, to_utc_datetime

logger = get_logger("standardize")


class Standardizer:
    """
    Standardizes raw air quality and meteorological measurements into uniform types,
    canonical units, and UTC timestamps.
    """

    def __init__(self, config_dict: Optional[Dict[str, Any]] = None):
        self.config = config_dict or load_config()
        self.unit_conv_cfg = self.config.get("unit_conversions", {})
        self.pollutant_cfg = self.unit_conv_cfg.get("pollutants", {})
        
        # Build alias map for pollutant names
        self.pollutant_alias_map = self._build_pollutant_alias_map()

    def _build_pollutant_alias_map(self) -> Dict[str, str]:
        alias_map = {}
        for canonical, info in self.pollutant_cfg.items():
            canonical_clean = canonical.lower().strip()
            alias_map[canonical_clean] = canonical_clean
            for alias in info.get("aliases", []):
                alias_map[alias.lower().strip()] = canonical_clean
        # Hardcoded common variations
        common_extras = {
            "pm2.5": "pm25", "pm 2.5": "pm25", "pm25": "pm25", "particulate 2.5": "pm25",
            "pm10": "pm10", "pm 10": "pm10", "particulate 10": "pm10",
            "no2": "no2", "nitrogen dioxide": "no2", "nitrogendioxide": "no2",
            "so2": "so2", "sulfur dioxide": "so2", "sulphur dioxide": "so2",
            "co": "co", "carbon monoxide": "co",
            "o3": "o3", "ozone": "o3", "ground ozone": "o3"
        }
        for k, v in common_extras.items():
            alias_map[k] = v
        return alias_map

    def canonicalize_pollutant(self, raw_pollutant: str) -> Optional[str]:
        """Maps any pollutant variant to canonical identifier: pm25, pm10, no2, so2, co, o3."""
        if not raw_pollutant:
            return None
        clean = str(raw_pollutant).lower().strip().replace("-", "").replace("_", "")
        # Try direct or cleaned match
        if clean in self.pollutant_alias_map:
            return self.pollutant_alias_map[clean]
        for alias, canon in self.pollutant_alias_map.items():
            if alias.replace("-", "").replace("_", "").replace(" ", "") == clean:
                return canon
        return None

    def canonicalize_station(self, raw_station: str) -> Optional[str]:
        """Normalizes an OpenAQ-provided station ID without remapping it."""
        if not raw_station:
            return None
        return str(raw_station).strip().upper()

    def convert_unit(self, value: Optional[float], raw_unit: str, pollutant: str) -> Tuple[Optional[float], str]:
        """
        Converts concentration to canonical unit (µg/m³ for PM/NO2/SO2/O3, mg/m³ for CO)
        using chemical molar mass and SATP standard conditions (25°C, 101.325 kPa).
        Preserves None/NaN safely.
        """
        if value is None or (isinstance(value, (int, float)) and math.isnan(value)):
            canon_unit = "mg/m³" if pollutant == "co" else "µg/m³"
            return None, canon_unit

        pol_info = self.pollutant_cfg.get(pollutant, {})
        canonical_unit = pol_info.get("canonical_unit", "µg/m³")
        clean_unit = str(raw_unit).lower().strip() if raw_unit else ""

        # Normalize common unit text
        clean_unit = clean_unit.replace("ug/m3", "µg/m³").replace("ug/m^3", "µg/m³").replace("µg/m3", "µg/m³")
        clean_unit = clean_unit.replace("mg/m3", "mg/m³").replace("mg/m^3", "mg/m³")

        # 1. Direct match with canonical
        if clean_unit in (canonical_unit.lower(), ""):
            return float(value), canonical_unit

        # 2. Check predefined conversion factors
        conv_factors = pol_info.get("conversion_factors", {})
        for u, factor in conv_factors.items():
            if clean_unit == u.lower():
                return round(float(value) * factor, 4), canonical_unit

        # 3. Chemical molar mass formula if gas in ppb or ppm
        molar_mass = pol_info.get("molar_mass_g_mol")
        molar_volume = self.unit_conv_cfg.get("molar_volume_liters", 24.454)

        if molar_mass:
            if clean_unit == "ppb":
                # µg/m³ = ppb * Molar_Mass / 24.454
                ug_m3 = (float(value) * molar_mass) / molar_volume
                if canonical_unit == "mg/m³":
                    return round(ug_m3 / 1000.0, 4), canonical_unit
                return round(ug_m3, 4), canonical_unit
            elif clean_unit == "ppm":
                # µg/m³ = ppm * 1000 * Molar_Mass / 24.454
                ug_m3 = (float(value) * 1000.0 * molar_mass) / molar_volume
                if canonical_unit == "mg/m³":
                    return round(ug_m3 / 1000.0, 4), canonical_unit
                return round(ug_m3, 4), canonical_unit

        # If no explicit conversion rule exists, return value as-is and log note
        return float(value), canonical_unit

    def standardize_measurement_row(self, row: Dict[str, Any]) -> Dict[str, Any]:
        """
        Standardizes a single raw record:
        - Maps pollutant name
        - Converts units to µg/m³ (or mg/m³ for CO)
        - Normalizes timestamp to UTC and Local (Asia/Kolkata)
        - Preserves raw values
        """
        raw_pollutant = row.get("pollutant") or row.get("parameter")
        canonical_pollutant = self.canonicalize_pollutant(raw_pollutant)
        raw_station = row.get("station_id") or row.get("location") or row.get("station_name")
        canonical_station = self.canonicalize_station(raw_station)

        raw_val = row.get("value")
        try:
            raw_numeric = float(raw_val) if raw_val is not None and not pd.isna(raw_val) else None
        except (ValueError, TypeError):
            raw_numeric = None

        raw_unit = str(row.get("unit", "")).strip()
        standardized_val, std_unit = self.convert_unit(raw_numeric, raw_unit, canonical_pollutant or "")

        # Datetime parsing to UTC
        raw_time = row.get("timestamp_utc") or row.get("date") or row.get("datetime")
        ts_utc = to_utc_datetime(raw_time)
        ts_local = None
        if ts_utc:
            # Local time is UTC + 5:30 (Asia/Kolkata)
            ts_local = ts_utc + pd.Timedelta(hours=5, minutes=30)

        # Unique reading identifier
        reading_id = f"{canonical_station}_{ts_utc.strftime('%Y%m%d%H%M')}_{canonical_pollutant}" if (canonical_station and ts_utc and canonical_pollutant) else None

        return {
            "reading_id": reading_id,
            "station_id": canonical_station,
            "timestamp_utc": ts_utc,
            "timestamp_local": ts_local,
            "pollutant": canonical_pollutant,
            "raw_value": raw_numeric,
            "raw_unit": raw_unit,
            "standardized_value": standardized_val,
            "standardized_unit": std_unit,
            "source_name": row.get("source_name", "OpenAQ"),
            "source_payload_id": row.get("source_payload_id"),
        }

    def standardize_dataframe(self, df: pd.DataFrame) -> pd.DataFrame:
        """Processes an entire DataFrame of measurements into standardized schema using vectorized transformations."""
        if df.empty:
            return pd.DataFrame()

        # Helper to coalesce columns row-wise across heterogeneous schemas
        def _coalesce_cols(candidates: List[str], default=None) -> pd.Series:
            res = None
            for col in candidates:
                if col in df.columns:
                    s = df[col].copy()
                    if s.dtype == object or pd.api.types.is_string_dtype(s):
                        s = s.replace(r"^\s*$", np.nan, regex=True)
                    if res is None:
                        res = s
                    else:
                        res = res.combine_first(s)
            if res is None:
                return pd.Series([default] * len(df), index=df.index)
            return res

        # Vectorized pollutant mapping
        raw_pol = _coalesce_cols(["pollutant", "parameter"], default=None)
        canonical_pollutants = raw_pol.map(self.canonicalize_pollutant)

        # Vectorized station canonicalization
        raw_st = _coalesce_cols(["station_id", "location", "station_name"], default=None)
        canonical_stations = raw_st.map(self.canonicalize_station)

        # Vectorized raw numeric value parsing
        raw_val_series = _coalesce_cols(["value", "raw_value"], default=np.nan)
        raw_numeric = pd.to_numeric(raw_val_series, errors="coerce")

        # Vectorized raw unit cleaning
        raw_unit_series = _coalesce_cols(["unit", "units", "raw_unit"], default="")
        raw_unit = raw_unit_series.fillna("").astype(str).str.strip()

        # Vectorized timestamp parsing
        raw_ts = _coalesce_cols(["timestamp_utc", "date.utc", "timestamp", "date", "datetime"], default=None)
        ts_utc = pd.to_datetime(raw_ts, utc=True, errors="coerce").dt.tz_localize(None)
        ts_local = ts_utc + pd.Timedelta(hours=5, minutes=30)

        # Vectorized unit conversion by distinct (pollutant, unit) combinations
        standardized_val = raw_numeric.copy()
        standardized_unit = pd.Series(["µg/m³"] * len(df), index=df.index, dtype=object)

        combo_tuples = list(zip(canonical_pollutants, raw_unit))
        unique_combos = set(combo_tuples)
        conv_cache = {}
        for pol, u in unique_combos:
            if pol is not None:
                factor_val, std_u = self.convert_unit(1.0, u, pol)
                conv_cache[(pol, u)] = (factor_val if factor_val is not None else 1.0, std_u)
            else:
                conv_cache[(pol, u)] = (1.0, "µg/m³")

        combo_series = pd.Series(combo_tuples, index=df.index)
        for (pol, u), (factor, std_u) in conv_cache.items():
            mask = combo_series == (pol, u)
            if mask.any():
                standardized_val.loc[mask] = (raw_numeric.loc[mask] * factor).round(4)
                standardized_unit.loc[mask] = std_u

        # Vectorized reading identifier generation
        valid_id_mask = canonical_stations.notna() & ts_utc.notna() & canonical_pollutants.notna()
        ts_str = ts_utc.dt.strftime('%Y%m%d%H%M')
        reading_ids = pd.Series([None] * len(df), index=df.index, dtype=object)
        reading_ids.loc[valid_id_mask] = (
            canonical_stations.loc[valid_id_mask].astype(str) + "_" +
            ts_str.loc[valid_id_mask] + "_" +
            canonical_pollutants.loc[valid_id_mask].astype(str)
        )

        res_df = pd.DataFrame({
            "reading_id": reading_ids,
            "station_id": canonical_stations,
            "timestamp_utc": ts_utc,
            "timestamp_local": ts_local,
            "pollutant": canonical_pollutants,
            "raw_value": raw_numeric,
            "raw_unit": raw_unit,
            "standardized_value": standardized_val,
            "standardized_unit": standardized_unit,
            "source_name": df["source_name"] if "source_name" in df.columns else "OpenAQ",
            "source_payload_id": df["source_payload_id"] if "source_payload_id" in df.columns else None,
        })

        # Drop rows where station or pollutant or timestamp could not be resolved
        res_df = res_df.dropna(subset=["station_id", "pollutant", "timestamp_utc"])
        
        # Deduplicate on (station_id, timestamp_utc, pollutant) keeping last
        res_df = res_df.drop_duplicates(subset=["station_id", "timestamp_utc", "pollutant"], keep="last")
        return res_df
