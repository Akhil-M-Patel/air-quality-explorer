"""
Automated Unit Tests for Stage 4: Weather Integration
Tests spatial and temporal matching against configured thresholds
(max distance: 15 km, max time delta: ±30 min).
"""

import pytest
import pandas as pd
from datetime import datetime, timedelta
from src.join_weather import WeatherIntegrator


@pytest.fixture
def weather_integrator():
    return WeatherIntegrator()


def test_weather_matching_within_limits(weather_integrator):
    """
    Test successful match when observation is within 15 km and ±30 minutes.
    PUNE-SHIV (18.5314, 73.8446) is ~1.8 km from weather station (18.5204, 73.8567).
    """
    aq_df = pd.DataFrame([{
        "reading_id": "r1",
        "station_id": "PUNE-SHIV",
        "timestamp_utc": "2026-10-01 10:00:00",
        "pollutant": "pm25",
        "standardized_value": 45.0,
        "latitude": 18.5314,
        "longitude": 73.8446
    }])

    weather_df = pd.DataFrame([{
        "weather_id": "w1",
        "weather_station_id": "Open-Meteo-Pune-Central",
        "timestamp_utc": "2026-10-01 10:00:00",
        "latitude": 18.5204,
        "longitude": 73.8567,
        "temperature_c": 28.5,
        "relative_humidity_pct": 65.0,
        "wind_speed_mps": 3.2,
        "wind_direction_deg": 240.0,
        "surface_pressure_hpa": 1012.0,
        "precipitation_mm": 0.0
    }])

    matched_df, unmatched_df, stats = weather_integrator.match_observations(aq_df, weather_df)

    assert stats["successfully_matched"] == 1
    assert stats["unmatched_records"] == 0
    assert matched_df["weather_matched"].iloc[0] is True or matched_df["weather_matched"].iloc[0] == 1
    assert matched_df["temperature_c"].iloc[0] == 28.5
    assert matched_df["weather_distance_km"].iloc[0] < 15.0


def test_rejection_distance_exceeds_threshold(weather_integrator):
    """
    Test rejection when weather station is farther than max_distance_km (15 km).
    Point at lat=18.80, lon=74.20 is ~50 km away.
    """
    aq_df = pd.DataFrame([{
        "reading_id": "r_far",
        "station_id": "PUNE-FAR",
        "timestamp_utc": "2026-10-01 10:00:00",
        "pollutant": "pm25",
        "standardized_value": 45.0,
        "latitude": 18.8000,
        "longitude": 74.2000
    }])

    weather_df = pd.DataFrame([{
        "weather_id": "w1",
        "weather_station_id": "Open-Meteo-Pune-Central",
        "timestamp_utc": "2026-10-01 10:00:00",
        "latitude": 18.5204,
        "longitude": 73.8567,
        "temperature_c": 28.5,
        "relative_humidity_pct": 65.0,
        "wind_speed_mps": 3.2,
        "wind_direction_deg": 240.0,
        "surface_pressure_hpa": 1012.0,
        "precipitation_mm": 0.0
    }])

    matched_df, unmatched_df, stats = weather_integrator.match_observations(aq_df, weather_df)

    assert stats["successfully_matched"] == 0
    assert stats["unmatched_records"] == 1
    assert "exceeds maximum limit" in unmatched_df["rejection_reason"].iloc[0]


def test_rejection_time_delta_exceeds_threshold(weather_integrator):
    """
    Test rejection when closest weather observation timestamp differs by > 30 minutes.
    """
    aq_df = pd.DataFrame([{
        "reading_id": "r_late",
        "station_id": "PUNE-SHIV",
        "timestamp_utc": "2026-10-01 10:45:00",  # 45 minutes after weather observation
        "pollutant": "pm25",
        "standardized_value": 45.0,
        "latitude": 18.5314,
        "longitude": 73.8446
    }])

    weather_df = pd.DataFrame([{
        "weather_id": "w1",
        "weather_station_id": "Open-Meteo-Pune-Central",
        "timestamp_utc": "2026-10-01 10:00:00",
        "latitude": 18.5204,
        "longitude": 73.8567,
        "temperature_c": 28.5,
        "relative_humidity_pct": 65.0,
        "wind_speed_mps": 3.2,
        "wind_direction_deg": 240.0,
        "surface_pressure_hpa": 1012.0,
        "precipitation_mm": 0.0
    }])

    matched_df, unmatched_df, stats = weather_integrator.match_observations(aq_df, weather_df)

    assert stats["successfully_matched"] == 0
    assert stats["unmatched_records"] == 1
    assert "time delta" in unmatched_df["rejection_reason"].iloc[0]


def test_weather_integration_no_cartesian_product_on_varying_coords(weather_integrator):
    """
    Test that observations for the same station-timestamp with non-uniform coordinates
    (e.g. one valid lat/lon, one None) do not trigger Cartesian product row duplication.
    """
    aq = pd.DataFrame([
        {"reading_id": "r1", "station_id": "UNKNOWN", "timestamp_utc": "2026-03-01 10:00:00", "latitude": 18.5, "longitude": 73.8, "pollutant": "pm25"},
        {"reading_id": "r2", "station_id": "UNKNOWN", "timestamp_utc": "2026-03-01 10:00:00", "latitude": None, "longitude": None, "pollutant": "pm10"},
    ])
    w = pd.DataFrame([{
        "weather_id": "w1", "station_id": "W1", "timestamp_utc": "2026-03-01 10:00:00",
        "latitude": 18.5, "longitude": 73.8, "temperature_c": 25.0, "relative_humidity_pct": 50.0,
        "wind_speed_mps": 2.0, "wind_direction_deg": 180.0, "surface_pressure_hpa": 1010.0, "precipitation_mm": 0.0
    }])

    res, unmatched, stats = weather_integrator.match_observations(aq, w)
    assert len(res) == len(aq) == 2
    assert stats["successfully_matched"] == 2
    assert stats["unmatched_records"] == 0


def test_weather_integration_configurable_time_delta_window():
    """
    Test that configured max_time_delta_minutes > 60 min (e.g. 90 min) expands candidate window
    and matches observations within allowable tolerance.
    """
    wi90 = WeatherIntegrator(config_dict={"weather_matching": {"max_time_delta_minutes": 90, "max_distance_km": 15.0}})
    aq = pd.DataFrame([{
        "reading_id": "r1", "station_id": "PUNE-SHIV", "timestamp_utc": "2026-10-01 11:15:00",
        "pollutant": "pm25", "standardized_value": 25.0, "latitude": 18.5314, "longitude": 73.8446
    }])
    w = pd.DataFrame([{
        "weather_id": "w1", "weather_station_id": "W1", "timestamp_utc": "2026-10-01 10:00:00",
        "latitude": 18.5314, "longitude": 73.8446, "temperature_c": 25.0, "relative_humidity_pct": 50.0,
        "wind_speed_mps": 2.0, "wind_direction_deg": 180.0, "surface_pressure_hpa": 1010.0, "precipitation_mm": 0.0
    }])

    res, unmatched, stats = wi90.match_observations(aq, w)
    assert stats["successfully_matched"] == 1
    assert stats["unmatched_records"] == 0
    assert bool(res["weather_matched"].iloc[0]) is True
