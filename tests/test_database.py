"""
Automated Unit Tests for Database Architecture and Idempotent Operations
Tests schema migration, table creation, station upserts, and duplicate prevention.
"""

import pytest
import pandas as pd
from datetime import datetime
from src.db import DatabaseManager


@pytest.fixture
def test_db(tmp_path):
    # Initialize a clean temporary SQLite database
    db_file = tmp_path / "test_aq.db"
    mgr = DatabaseManager(force_sqlite=True)
    # Redirect engine to temp db
    from sqlalchemy import create_engine
    mgr._pg_engine = create_engine(f"sqlite:///{db_file.as_posix()}")
    mgr._is_postgres_active = False
    mgr.execute_schema_migration()
    return mgr


def test_schema_migration(test_db):
    """Test that all required tables are created in the database."""
    tables_to_verify = [
        "stations", "validated_readings", "weather_observations",
        "hourly_summary", "daily_summary", "exceedances",
        "unmatched_records", "data_quality_reports", "ingestion_logs"
    ]
    for tbl in tables_to_verify:
        df = test_db.fetch_dataframe(f"SELECT count(*) as cnt FROM {tbl};")
        assert df.iloc[0]["cnt"] == 0


def test_idempotent_station_upsert(test_db):
    """Test that upserting stations multiple times does not create duplicates."""
    stations_data = pd.DataFrame([
        {
            "station_id": "PUNE-TEST",
            "station_name": "Test Station 1",
            "city": "Pune",
            "state": "MH",
            "country": "India",
            "latitude": 18.52,
            "longitude": 73.85,
            "elevation_m": 560,
            "location_type": "Urban",
            "associated_weather_station": "W1",
            "installation_date": "2021-01-01",
            "dominant_sources": "Traffic"
        }
    ])

    # First insert
    test_db.upsert_stations(stations_data)
    cnt1 = test_db.fetch_dataframe("SELECT count(*) as cnt FROM stations;").iloc[0]["cnt"]
    assert cnt1 == 1

    # Second insert with updated name
    stations_data["station_name"] = "Updated Test Station 1"
    test_db.upsert_stations(stations_data)
    cnt2 = test_db.fetch_dataframe("SELECT count(*) as cnt FROM stations;").iloc[0]["cnt"]
    assert cnt2 == 1  # Still 1 station, no duplicate row

    name = test_db.fetch_dataframe("SELECT station_name FROM stations WHERE station_id = 'PUNE-TEST';").iloc[0]["station_name"]
    assert name == "Updated Test Station 1"


def test_idempotent_readings_upsert(test_db):
    """Test that rerun of readings upsert does not violate unique constraints or duplicate rows."""
    readings = pd.DataFrame([
        {
            "reading_id": "R1",
            "station_id": "PUNE-TEST",
            "timestamp_utc": "2026-10-01 10:00:00",
            "timestamp_local": "2026-10-01 15:30:00",
            "pollutant": "pm25",
            "raw_value": 45.0,
            "raw_unit": "µg/m³",
            "standardized_value": 45.0,
            "standardized_unit": "µg/m³",
            "quality_flag": "VALID",
            "flag_reason": None,
            "source_name": "OpenAQ",
            "source_payload_id": None
        }
    ])

    test_db.upsert_dataframe(readings, "validated_readings", ["reading_id"])
    assert test_db.fetch_dataframe("SELECT count(*) as cnt FROM validated_readings;").iloc[0]["cnt"] == 1

    # Re-insert identical row
    test_db.upsert_dataframe(readings, "validated_readings", ["reading_id"])
    assert test_db.fetch_dataframe("SELECT count(*) as cnt FROM validated_readings;").iloc[0]["cnt"] == 1
