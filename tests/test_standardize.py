"""
Automated Unit Tests for Stage 2: Data Standardization
Tests pollutant alias mapping, unit conversions (ppb/ppm to µg/m³), timestamp parsing,
and null/duplicate handling.
"""

import pytest
import pandas as pd
from datetime import datetime
from src.standardize import Standardizer


@pytest.fixture
def standardizer():
    return Standardizer()


def test_pollutant_name_standardization(standardizer):
    """Test mapping of various pollutant spelling and abbreviation variants."""
    assert standardizer.canonicalize_pollutant("PM 2.5") == "pm25"
    assert standardizer.canonicalize_pollutant("pm25") == "pm25"
    assert standardizer.canonicalize_pollutant("PM2.5") == "pm25"
    assert standardizer.canonicalize_pollutant("PM 10") == "pm10"
    assert standardizer.canonicalize_pollutant("pm10") == "pm10"
    assert standardizer.canonicalize_pollutant("Nitrogen Dioxide") == "no2"
    assert standardizer.canonicalize_pollutant("NO2") == "no2"
    assert standardizer.canonicalize_pollutant("SO2") == "so2"
    assert standardizer.canonicalize_pollutant("Carbon Monoxide") == "co"
    assert standardizer.canonicalize_pollutant("Ozone") == "o3"
    assert standardizer.canonicalize_pollutant("unknown_gas") is None


def test_unit_conversion_particulate_matter(standardizer):
    """Test PM2.5 and PM10 unit conversion from mg/m³ to standard µg/m³."""
    # 0.05 mg/m³ = 50.0 µg/m³
    val, unit = standardizer.convert_unit(0.05, "mg/m³", "pm25")
    assert val == 50.0
    assert unit == "µg/m³"

    # Already in µg/m³
    val, unit = standardizer.convert_unit(35.2, "µg/m³", "pm25")
    assert val == 35.2
    assert unit == "µg/m³"


def test_unit_conversion_gas_ppb_to_ug_m3(standardizer):
    """
    Test chemical molar mass conversion:
    At SATP (25°C, 101.325 kPa), 1 ppb NO2 = 1.8813 µg/m³
    """
    val, unit = standardizer.convert_unit(10.0, "ppb", "no2")
    # 10 * 46.0055 / 24.454 = 18.8131
    assert pytest.approx(val, rel=1e-2) == 18.81
    assert unit == "µg/m³"


def test_unit_conversion_co_ppm_to_mg_m3(standardizer):
    """
    Test CO unit conversion from ppm to canonical mg/m³:
    1 ppm CO = 1.145 mg/m³
    """
    val, unit = standardizer.convert_unit(2.0, "ppm", "co")
    assert pytest.approx(val, rel=1e-2) == 2.29
    assert unit == "mg/m³"


def test_station_canonicalization(standardizer):
    """Keep station IDs assigned by OpenAQ rather than remapping local aliases."""
    assert standardizer.canonicalize_station("openaq-123") == "OPENAQ-123"
    assert standardizer.canonicalize_station("OPENAQ-987") == "OPENAQ-987"


def test_standardize_dataframe_null_and_duplicates(standardizer):
    """Test DataFrame standardization, null preservation, and deduplication."""
    sample_data = pd.DataFrame([
        {"station_id": "OPENAQ-123", "pollutant": "PM2.5", "value": 45.0, "unit": "µg/m³", "timestamp_utc": "2026-10-01 10:00:00"},
        # Duplicate observation
        {"station_id": "OPENAQ-123", "pollutant": "pm25", "value": 45.0, "unit": "µg/m³", "timestamp_utc": "2026-10-01 10:00:00"},
        # Different pollutant
        {"station_id": "OPENAQ-123", "pollutant": "NO2", "value": 20.0, "unit": "ppb", "timestamp_utc": "2026-10-01 10:00:00"},
    ])

    res = standardizer.standardize_dataframe(sample_data)
    # Duplicate on (station, time, pollutant) should be reduced to 2 unique rows
    assert len(res) == 2
    assert "reading_id" in res.columns
    assert res[res["pollutant"] == "pm25"]["standardized_value"].iloc[0] == 45.0


def test_standardize_heterogeneous_column_aliases(standardizer):
    """
    Test that batches with mixed column names (e.g. 'pollutant' vs 'parameter',
    'station_id' vs 'location', 'value' vs 'raw_value') coalesce properly row-wise
    without dropping records.
    """
    sample_data = pd.DataFrame([
        {"station_id": "OPENAQ-123", "pollutant": "PM2.5", "value": 45.0, "unit": "µg/m³", "timestamp_utc": "2026-10-01 10:00:00"},
        {"location": "OPENAQ-456", "parameter": "PM10", "raw_value": 85.0, "raw_unit": "µg/m³", "date": "2026-10-01 10:00:00"},
        {"station_name": "OPENAQ-789", "parameter": "NO2", "value": 25.0, "units": "ppb", "date.utc": "2026-10-01 10:00:00"},
    ])

    res = standardizer.standardize_dataframe(sample_data)
    assert len(res) == 3
    stations = set(res["station_id"])
    pollutants = set(res["pollutant"])
    assert stations == {"OPENAQ-123", "OPENAQ-456", "OPENAQ-789"}
    assert pollutants == {"pm25", "pm10", "no2"}
