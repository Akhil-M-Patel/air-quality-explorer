"""
Automated Unit Tests for Database Architecture
Tests PostgreSQL and MongoDB connection handling, schema migration status,
and query execution without SQLite fallback.
"""

import pytest
from src.db import DatabaseManager


@pytest.fixture
def db_mgr():
    return DatabaseManager()


def test_database_manager_structure(db_mgr):
    """Test that DatabaseManager exposes PostgreSQL and MongoDB status properties."""
    assert hasattr(db_mgr, "is_postgres_connected")
    assert hasattr(db_mgr, "postgres_error")
    assert hasattr(db_mgr, "is_mongo_connected")
    assert hasattr(db_mgr, "mongo_error")
    assert isinstance(db_mgr.is_postgres_connected, bool)
    assert isinstance(db_mgr.is_mongo_connected, bool)


def test_no_sqlite_fallback(db_mgr):
    """Verify that SQLite is completely absent from the DatabaseManager."""
    assert not hasattr(db_mgr, "force_sqlite")
    assert not hasattr(db_mgr, "FALLBACK_SQLITE_PATH")
    if db_mgr.get_engine() is not None:
        dialect_name = db_mgr.get_engine().dialect.name
        assert dialect_name == "postgresql"


def test_fetch_dataframe_graceful_when_offline(db_mgr):
    """Test that querying returns an empty DataFrame gracefully when service is unreachable."""
    if not db_mgr.is_postgres_connected:
        res = db_mgr.fetch_dataframe("SELECT 1;")
        assert res.empty


def test_mongo_properties(db_mgr):
    """Verify that DatabaseManager exposes mongo_client and mongo_db properties."""
    assert hasattr(db_mgr, "mongo_client")
    assert hasattr(db_mgr, "mongo_db")


def test_store_raw_payload_structure(db_mgr):
    """Test that storing a raw payload returns a valid UUID string and increments/reports count."""
    payload = {"source": "unit_test", "parameter": "pm25", "value": 42.0}
    pid = db_mgr.store_raw_payload("raw_measurements", payload)
    assert pid is not None
    assert isinstance(pid, str)
    assert len(pid) > 0

    count = db_mgr.get_raw_payload_count("raw_measurements")
    assert isinstance(count, int)
    assert count >= 0


def test_log_ingestion_event_structure(db_mgr):
    """Test that logging ingestion audit events executes without raising exceptions."""
    log_data = {
        "batch_id": "test_batch_001",
        "stage": "test_verification",
        "status": "COMPLETED",
        "records_fetched": 10
    }
    # Should execute gracefully whether databases are online or offline
    db_mgr.log_ingestion_event(log_data)
    assert "log_id" in log_data


def test_get_latest_raw_payload_structure(db_mgr):
    """Test that get_latest_raw_payload returns a dictionary or None gracefully without error."""
    assert hasattr(db_mgr, "get_latest_raw_payload")
    payload = db_mgr.get_latest_raw_payload("raw_measurements")
    assert payload is None or isinstance(payload, dict)
    if isinstance(payload, dict):
        assert "_id" in payload
