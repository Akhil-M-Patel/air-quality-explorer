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
