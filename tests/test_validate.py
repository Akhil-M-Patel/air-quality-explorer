"""
Automated Unit Tests for Stage 3: Data Validation
Tests detection of negative values, out-of-range bounds, stuck sensors,
missing intervals, and duplicate observations.
"""

import pytest
import pandas as pd
from datetime import datetime, timedelta
from src.validate import DataValidator


@pytest.fixture
def validator():
    return DataValidator()


def test_negative_reading_detection(validator):
    """Test that negative concentration readings are flagged as OUT_OF_RANGE."""
    record = {
        "station_id": "PUNE-SHIV",
        "timestamp_utc": pd.to_datetime("2026-10-01 10:00:00"),
        "pollutant": "pm25",
        "standardized_value": -12.5,
    }
    flag, reason = validator.validate_reading_record(record)
    assert flag == "OUT_OF_RANGE"
    assert "Negative" in reason


def test_out_of_range_spike_detection(validator):
    """Test that concentrations exceeding physical limits (e.g. >1000 µg/m³ for PM2.5) are flagged."""
    record = {
        "station_id": "PUNE-SHIV",
        "timestamp_utc": pd.to_datetime("2026-10-01 10:00:00"),
        "pollutant": "pm25",
        "standardized_value": 2500.0,
    }
    flag, reason = validator.validate_reading_record(record)
    assert flag == "OUT_OF_RANGE"
    assert "exceeds physical bounds" in reason


def test_missing_value_detection(validator):
    """Test that null or NaN measurements are flagged as MISSING_VALUE without crashing."""
    record = {
        "station_id": "PUNE-SHIV",
        "timestamp_utc": pd.to_datetime("2026-10-01 10:00:00"),
        "pollutant": "pm25",
        "standardized_value": None,
    }
    flag, reason = validator.validate_reading_record(record)
    assert flag == "MISSING_VALUE"


def test_valid_reading(validator):
    """Test that normal, plausible measurement is marked as VALID."""
    record = {
        "station_id": "PUNE-SHIV",
        "timestamp_utc": pd.to_datetime("2026-10-01 10:00:00"),
        "pollutant": "pm25",
        "standardized_value": 45.2,
    }
    flag, reason = validator.validate_reading_record(record)
    assert flag == "VALID"
    assert reason is None


def test_stuck_sensor_detection(validator):
    """
    Test flatline / invariant sensor value detection:
    >= 6 consecutive identical readings should be flagged as STUCK_VALUE.
    """
    base_time = pd.to_datetime("2026-10-01 00:00:00")
    rows = []
    # 8 consecutive hours of identical 50.0 value
    for i in range(8):
        rows.append({
            "reading_id": f"rec_{i}",
            "station_id": "PUNE-SHIV",
            "timestamp_utc": base_time + timedelta(hours=i),
            "pollutant": "pm25",
            "standardized_value": 50.0,
            "quality_flag": "VALID",
            "flag_reason": None
        })

    df = pd.DataFrame(rows)
    validated = validator.detect_stuck_sensor_values(df)
    assert (validated["quality_flag"] == "STUCK_VALUE").all()


def test_missing_interval_detection(validator):
    """Test that temporal gaps in hourly records produce explicit MISSING_INTERVAL records."""
    base_time = pd.to_datetime("2026-10-01 00:00:00")
    # Hours 0, 1, 4 (missing hours 2 and 3)
    df = pd.DataFrame([
        {"reading_id": "r0", "station_id": "PUNE-SHIV", "timestamp_utc": base_time, "pollutant": "pm25", "standardized_value": 30.0},
        {"reading_id": "r1", "station_id": "PUNE-SHIV", "timestamp_utc": base_time + timedelta(hours=1), "pollutant": "pm25", "standardized_value": 32.0},
        {"reading_id": "r4", "station_id": "PUNE-SHIV", "timestamp_utc": base_time + timedelta(hours=4), "pollutant": "pm25", "standardized_value": 35.0},
    ])

    missing_df = validator.detect_missing_intervals(df)
    assert len(missing_df) == 2  # Hours 2 and 3
    assert (missing_df["quality_flag"] == "MISSING_INTERVAL").all()


def test_mixed_timezone_validation(validator):
    """Test that timestamps with mixed timezone offsets parse without AttributeError."""
    df = pd.DataFrame([
        {"reading_id": "r1", "station_id": "PUNE-SHIV", "timestamp_utc": "2026-10-01 10:00:00+00:00", "pollutant": "pm25", "standardized_value": 25.0},
        {"reading_id": "r2", "station_id": "PUNE-SHIV", "timestamp_utc": "2026-10-01 15:30:00+05:30", "pollutant": "pm25", "standardized_value": 25.0},
    ])
    validated, stats = validator.validate_dataframe(df, include_missing_intervals=False)
    assert stats["valid_records"] == 2
    assert (validated["quality_flag"] == "VALID").all()


def test_unregistered_pollutant_bounds_validation(validator):
    """Test that unconfigured pollutants fall back to default physical bounds [0.0, 1000.0]."""
    df = pd.DataFrame([
        {"reading_id": "r1", "station_id": "PUNE-SHIV", "timestamp_utc": "2026-10-01 10:00:00", "pollutant": "nh3", "standardized_value": 5000.0},
    ])
    validated, stats = validator.validate_dataframe(df, include_missing_intervals=False)
    assert validated["quality_flag"].iloc[0] == "OUT_OF_RANGE"
    assert "exceeds physical bounds [0.0, 1000.0]" in validated["flag_reason"].iloc[0]


def test_missing_interval_with_string_timestamps(validator):
    """Test that continuous string timestamps do not produce false MISSING_INTERVAL records."""
    df = pd.DataFrame([
        {"station_id": "PUNE-SHIV", "pollutant": "pm25", "timestamp_utc": "2026-10-01 10:00:00", "standardized_value": 25.0},
        {"station_id": "PUNE-SHIV", "pollutant": "pm25", "timestamp_utc": "2026-10-01 11:00:00", "standardized_value": 25.0},
        {"station_id": "PUNE-SHIV", "pollutant": "pm25", "timestamp_utc": "2026-10-01 12:00:00", "standardized_value": 25.0},
    ])
    missing = validator.detect_missing_intervals(df)
    assert len(missing) == 0
