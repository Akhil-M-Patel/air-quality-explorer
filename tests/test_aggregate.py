"""
Automated Unit Tests for Stage 5: Aggregation and Exceedances
Tests hourly/daily aggregations, EPA 18/24h completeness rule enforcement,
and regulatory (NAAQS) vs health (WHO 2021) threshold exceedance evaluations.
"""

import pytest
import pandas as pd
from datetime import datetime, timedelta, date
from src.aggregate import AggregatorEngine


@pytest.fixture
def aggregator():
    return AggregatorEngine()


def test_hourly_summary_computation(aggregator):
    """Test hourly grouping and pollutant pivot with calendar enrichment."""
    base_time = pd.to_datetime("2026-10-01 08:00:00")
    readings = pd.DataFrame([
        {"station_id": "PUNE-SHIV", "timestamp_utc": base_time, "pollutant": "pm25", "standardized_value": 50.0, "quality_flag": "VALID"},
        {"station_id": "PUNE-SHIV", "timestamp_utc": base_time, "pollutant": "pm10", "standardized_value": 110.0, "quality_flag": "VALID"},
        {"station_id": "PUNE-SHIV", "timestamp_utc": base_time, "pollutant": "no2", "standardized_value": 40.0, "quality_flag": "VALID"},
    ])

    hourly = aggregator.compute_hourly_summary(readings)
    assert len(hourly) == 1
    assert hourly["station_id"].iloc[0] == "PUNE-SHIV"
    assert hourly["pm25_mean"].iloc[0] == 50.0
    assert hourly["pm10_mean"].iloc[0] == 110.0
    assert hourly["no2_mean"].iloc[0] == 40.0
    assert bool(hourly["is_weekend"].iloc[0]) is False


def test_daily_completeness_18_hour_rule_valid(aggregator):
    """
    Test that days with >= 18 valid hours (e.g. 20 hours)
    are marked valid and have valid daily mean.
    """
    test_date = date(2026, 10, 1)
    base_dt = datetime(2026, 10, 1, 0, 0, 0)
    rows = []
    for h in range(20):  # 20 hours >= 18 required
        rows.append({
            "hourly_summary_id": f"s1_{h}",
            "station_id": "PUNE-SHIV",
            "date_local": test_date,
            "day_of_week": "Thursday",
            "is_weekend": False,
            "is_holiday": False,
            "season": "Post-Monsoon",
            "pm25_mean": 65.0,
            "pm25_min": 60.0,
            "pm25_max": 70.0,
            "pm10_mean": 120.0,
            "pm10_min": 100.0,
            "pm10_max": 140.0,
            "no2_mean": 45.0,
            "so2_mean": 20.0,
            "co_mean": 1.2,
            "o3_mean": 30.0,
        })

    hourly_df = pd.DataFrame(rows)
    daily = aggregator.compute_daily_summary(hourly_df)

    assert len(daily) == 1
    assert daily["pm25_valid_hours"].iloc[0] == 20
    assert daily["pm25_is_valid_day"].iloc[0] is True or daily["pm25_is_valid_day"].iloc[0] == 1
    assert daily["pm25_mean"].iloc[0] == 65.0


def test_daily_completeness_18_hour_rule_invalid(aggregator):
    """
    Test that days with < 18 valid hours (e.g. 10 hours)
    fail the completeness rule: pm25_is_valid_day=False and pm25_mean is None.
    """
    test_date = date(2026, 10, 2)
    rows = []
    for h in range(10):  # Only 10 hours < 18 required
        rows.append({
            "hourly_summary_id": f"s1_{h}",
            "station_id": "PUNE-SHIV",
            "date_local": test_date,
            "day_of_week": "Friday",
            "is_weekend": False,
            "is_holiday": False,
            "season": "Post-Monsoon",
            "pm25_mean": 65.0,
            "pm25_min": 60.0,
            "pm25_max": 70.0,
            "pm10_mean": None,
            "pm10_min": None,
            "pm10_max": None,
            "no2_mean": None,
            "so2_mean": None,
            "co_mean": None,
            "o3_mean": None,
        })

    hourly_df = pd.DataFrame(rows)
    daily = aggregator.compute_daily_summary(hourly_df)

    assert len(daily) == 1
    assert daily["pm25_valid_hours"].iloc[0] == 10
    assert bool(daily["pm25_is_valid_day"].iloc[0]) is False
    assert daily["pm25_mean"].iloc[0] is None or pd.isna(daily["pm25_mean"].iloc[0])


def test_threshold_exceedance_naaqs_vs_who(aggregator):
    """
    Test separate detection of NAAQS vs WHO exceedances:
    Daily PM2.5 = 70 µg/m³
    -> Exceeds NAAQS 24h limit (60.0 µg/m³) -> Regulatory Limit
    -> Exceeds WHO 2021 24h guideline (15.0 µg/m³) -> Health Guideline
    """
    daily_df = pd.DataFrame([{
        "daily_summary_id": "d1",
        "station_id": "PUNE-SHIV",
        "date_local": date(2026, 10, 1),
        "pm25_mean": 70.0,
        "pm25_is_valid_day": True,
        "pm10_mean": 80.0,  # Below NAAQS (100), but exceeds WHO (45)
        "pm10_is_valid_day": True,
        "no2_mean": 30.0,
        "so2_mean": 10.0,
        "co_mean": 1.0,
        "o3_mean": 20.0
    }])

    exceedances_df, summary = aggregator.calculate_exceedances(daily_df)

    assert not exceedances_df.empty
    # PM2.5 should exceed both NAAQS (60) and WHO (15)
    pm25_naaqs = exceedances_df[(exceedances_df["pollutant"] == "pm25") & (exceedances_df["standard_name"] == "NAAQS_24H")]
    pm25_who = exceedances_df[(exceedances_df["pollutant"] == "pm25") & (exceedances_df["standard_name"] == "WHO_2021_24H")]

    assert len(pm25_naaqs) == 1
    assert pm25_naaqs["standard_type"].iloc[0] == "REGULATORY_LIMIT"
    assert pm25_naaqs["exceedance_amount"].iloc[0] == 10.0  # 70 - 60

    assert len(pm25_who) == 1
    assert pm25_who["standard_type"].iloc[0] == "HEALTH_GUIDELINE"
    assert pm25_who["exceedance_amount"].iloc[0] == 55.0  # 70 - 15

    # PM10 (80 µg/m³): Should NOT exceed NAAQS (limit 100), but MUST exceed WHO (limit 45)
    pm10_naaqs = exceedances_df[(exceedances_df["pollutant"] == "pm10") & (exceedances_df["standard_name"] == "NAAQS_24H")]
    pm10_who = exceedances_df[(exceedances_df["pollutant"] == "pm10") & (exceedances_df["standard_name"] == "WHO_2021_24H")]

    assert len(pm10_naaqs) == 0
    assert len(pm10_who) == 1
    assert pm10_who["exceedance_amount"].iloc[0] == 35.0  # 80 - 45


def test_hourly_completeness_with_missing_values(aggregator):
    """
    Test that missing values (standardized_value is NaN) are counted in total observations,
    ensuring hourly completeness is not artificially inflated to 100%.
    """
    import numpy as np
    base_time = pd.to_datetime("2026-10-01 10:00:00")
    readings = pd.DataFrame([
        {"station_id": "PUNE-SHIV", "timestamp_utc": base_time, "pollutant": "pm25", "standardized_value": 25.0, "quality_flag": "VALID"},
        {"station_id": "PUNE-SHIV", "timestamp_utc": base_time, "pollutant": "pm10", "standardized_value": np.nan, "quality_flag": "MISSING_VALUE"},
        {"station_id": "PUNE-SHIV", "timestamp_utc": base_time, "pollutant": "no2", "standardized_value": np.nan, "quality_flag": "MISSING_VALUE"},
        {"station_id": "PUNE-SHIV", "timestamp_utc": base_time, "pollutant": "so2", "standardized_value": np.nan, "quality_flag": "MISSING_VALUE"},
    ])

    hourly = aggregator.compute_hourly_summary(readings)
    assert len(hourly) == 1
    assert hourly["valid_observation_count"].iloc[0] == 1
    # 1 valid out of 4 total observations = 25.0%
    assert hourly["hourly_completeness_pct"].iloc[0] == 25.0


def test_spark_aggregation_fallback_when_none(aggregator):
    """
    Test that execute_spark_aggregation falls back gracefully to
    vectorized compute_hourly_summary when spark_session is None.
    """
    base_time = pd.to_datetime("2026-10-01 08:00:00")
    readings = pd.DataFrame([
        {"station_id": "PUNE-SHIV", "timestamp_utc": base_time, "pollutant": "pm25", "standardized_value": 50.0, "quality_flag": "VALID"},
        {"station_id": "PUNE-SHIV", "timestamp_utc": base_time, "pollutant": "pm10", "standardized_value": 110.0, "quality_flag": "VALID"},
    ])
    result = aggregator.execute_spark_aggregation(None, readings)
    assert not result.empty
    assert result["station_id"].iloc[0] == "PUNE-SHIV"
    assert result["pm25_mean"].iloc[0] == 50.0


def test_pyspark_aggregation_execution(aggregator):
    """
    Test genuine PySpark distributed aggregation transformation.
    Verifies that execute_spark_aggregation leverages PySpark DataFrames,
    groupBy, and pivots, returning a populated DataFrame.
    Gracefully skips if JVM socket or PySpark is blocked/unavailable in the current environment.
    """
    from src.utils import get_spark_session

    spark = get_spark_session("PySparkUnitTest")
    if spark is None:
        pytest.skip("PySpark / JVM runtime unavailable in current execution environment")

    base_time = pd.to_datetime("2026-10-01 08:00:00")
    readings = pd.DataFrame([
        {"station_id": "PUNE-SHIV", "timestamp_utc": base_time, "pollutant": "pm25", "standardized_value": 55.0, "quality_flag": "VALID"},
        {"station_id": "PUNE-SHIV", "timestamp_utc": base_time, "pollutant": "pm10", "standardized_value": 115.0, "quality_flag": "VALID"},
        {"station_id": "PUNE-SHIV", "timestamp_utc": base_time, "pollutant": "no2", "standardized_value": 42.0, "quality_flag": "VALID"},
    ])

    result_df = aggregator.execute_spark_aggregation(spark, readings)
    assert not result_df.empty
    assert len(result_df) == 1
    assert result_df["station_id"].iloc[0] == "PUNE-SHIV"
    assert result_df["pm25_mean"].iloc[0] == 55.0
    assert result_df["pm10_mean"].iloc[0] == 115.0
    assert result_df["no2_mean"].iloc[0] == 42.0
    assert "hourly_summary_id" in result_df.columns
    assert "season" in result_df.columns
    assert result_df["season"].iloc[0] == "Post-Monsoon"
