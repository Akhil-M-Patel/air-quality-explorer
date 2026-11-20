"""
Analytics and Statistical Intelligence Module
Computes environmental analytics: diurnal profiles, seasonal distributions,
wind rose polar bins, correlation matrices, and exceedance summaries.
Explicitly highlights that correlation does not imply causation.
"""

from typing import Dict, Any, List, Optional, Tuple
import pandas as pd
import numpy as np

from src.utils import get_logger

logger = get_logger("analytics")


class EnvironmentalAnalytics:
    """
    Advanced statistical calculations for air quality and meteorology data.
    """

    @staticmethod
    def calculate_diurnal_profile(hourly_df: pd.DataFrame, pollutant: str = "pm25") -> pd.DataFrame:
        """
        Calculates 24-hour diurnal profile (mean, 25th percentile, 75th percentile)
        by hour of the day across stations.
        """
        col = f"{pollutant}_mean"
        if hourly_df.empty or col not in hourly_df.columns:
            return pd.DataFrame()

        valid_df = hourly_df.dropna(subset=[col, "hour_of_day"])
        
        profile = valid_df.groupby(["station_id", "hour_of_day"])[col].agg(
            mean="mean",
            median="median",
            p25=lambda x: np.percentile(x, 25),
            p75=lambda x: np.percentile(x, 75),
            count="count"
        ).reset_index()

        profile["mean"] = profile["mean"].round(2)
        profile["p25"] = profile["p25"].round(2)
        profile["p75"] = profile["p75"].round(2)
        return profile

    @staticmethod
    def calculate_weekday_vs_weekend(hourly_df: pd.DataFrame, pollutant: str = "pm25") -> pd.DataFrame:
        """
        Compares pollutant levels across weekdays vs weekends to measure traffic/industrial commute impact.
        """
        col = f"{pollutant}_mean"
        if hourly_df.empty or col not in hourly_df.columns:
            return pd.DataFrame()

        valid_df = hourly_df.dropna(subset=[col, "is_weekend"])
        comp = valid_df.groupby(["station_id", "is_weekend"])[col].agg(
            mean="mean",
            median="median",
            std="std",
            count="count"
        ).reset_index()
        comp["type"] = comp["is_weekend"].map({True: "Weekend", False: "Weekday"})
        return comp

    @staticmethod
    def calculate_wind_rose_bins(hourly_df: pd.DataFrame, pollutant: str = "pm25", n_sectors: int = 16) -> pd.DataFrame:
        """
        Bins wind direction into compass sectors (N, NNE, NE, etc.) and calculates
        mean pollutant concentration and wind speed distribution.
        """
        if hourly_df.empty or "wind_direction_deg" not in hourly_df.columns:
            return pd.DataFrame()

        col = f"{pollutant}_mean"
        valid_df = hourly_df.dropna(subset=["wind_direction_deg", "wind_speed_mps"]).copy()
        if col in valid_df.columns:
            valid_df = valid_df.dropna(subset=[col])

        if valid_df.empty:
            return pd.DataFrame()

        sector_width = 360.0 / n_sectors
        # Define 16 compass directions
        sectors = ["N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE",
                   "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW"]
        
        def assign_sector(deg):
            idx = int((deg + sector_width / 2.0) % 360 / sector_width)
            return sectors[idx % len(sectors)]

        valid_df["wind_sector"] = valid_df["wind_direction_deg"].apply(assign_sector)

        agg_dict = {
            "wind_speed_mps": ["mean", "count"],
        }
        if col in valid_df.columns:
            agg_dict[col] = "mean"

        rose = valid_df.groupby("wind_sector").agg(agg_dict).reset_index()
        rose.columns = ["wind_sector", "avg_wind_speed", "frequency", f"avg_{pollutant}"] if col in valid_df.columns else ["wind_sector", "avg_wind_speed", "frequency"]
        
        # Sort in compass order
        rose["sector_order"] = rose["wind_sector"].apply(lambda s: sectors.index(s) if s in sectors else 99)
        rose = rose.sort_values("sector_order").drop(columns=["sector_order"])
        return rose

    @staticmethod
    def calculate_weather_correlations(hourly_df: pd.DataFrame) -> Tuple[pd.DataFrame, str]:
        """
        Computes Pearson correlation matrix between pollutants and meteorological variables.
        Returns correlation matrix and a scientific disclaimer reminding users that
        correlation does not establish causation.
        """
        disclaimer = (
            "SCIENTIFIC ADVISORY: Statistical correlation between weather parameters "
            "(e.g., temperature, humidity, wind) and pollutant concentrations does NOT establish direct causation. "
            "Atmospheric dynamics involve complex non-linear photochemical reactions, boundary-layer "
            "inversion trapping, and secondary aerosol precursors."
        )
        if hourly_df.empty:
            return pd.DataFrame(), disclaimer

        cols_to_check = [
            "pm25_mean", "pm10_mean", "no2_mean", "so2_mean", "co_mean", "o3_mean",
            "temperature_c", "relative_humidity_pct", "wind_speed_mps", "surface_pressure_hpa", "precipitation_mm"
        ]
        available_cols = [c for c in cols_to_check if c in hourly_df.columns and hourly_df[c].notna().sum() > 5]

        if len(available_cols) < 2:
            return pd.DataFrame(), disclaimer

        corr_matrix = hourly_df[available_cols].corr(method="pearson").round(3)
        return corr_matrix, disclaimer
