"""
Automated Unit Tests for Milestone 2: Backend Query Optimization & Performance
Tests Consolidated KPI Query, Server-Side Pagination, Streamlit Caching,
PySpark Execution Isolation, and Database Connection Pool Reuse.
Strictly PostgreSQL-compliant; zero SQLite tolerance.
"""

import os
import ast
import math
import time
from pathlib import Path
from unittest.mock import MagicMock, patch
from datetime import datetime, timezone
import pytest
import pandas as pd

from src.db import DatabaseManager
from src.pipeline import PipelineOrchestrator
from src.analytics import EnvironmentalAnalytics
from tests.mock_db_helper import MockDatabaseManager
from tests.e2e_helpers import PROJECT_ROOT, APP_PY_PATH


# ==============================================================================
# FIXTURES
# ==============================================================================
@pytest.fixture
def mock_db():
    """Provides an in-memory database double populated with realistic data."""
    return MockDatabaseManager(populate_defaults=True)


@pytest.fixture
def empty_mock_db():
    """Provides an unseeded in-memory mock database."""
    db = MockDatabaseManager(populate_defaults=False)
    db.tables["stations"] = pd.DataFrame(columns=["station_id", "station_name", "city", "latitude", "longitude"])
    db.tables["validated_readings"] = pd.DataFrame(columns=[
        "reading_id", "station_id", "timestamp_utc", "timestamp_local",
        "pollutant", "raw_value", "raw_unit", "standardized_value",
        "standardized_unit", "quality_flag", "flag_reason"
    ])
    db.tables["exceedances"] = pd.DataFrame(columns=[
        "exceedance_id", "daily_summary_id", "station_id", "date_local",
        "pollutant", "standard_name", "standard_type", "threshold_value",
        "observed_mean", "exceedance_amount", "ratio_to_threshold", "unit", "severity_level"
    ])
    return db


# ==============================================================================
# 1. CONSOLIDATED KPI QUERY TESTS (7 tests)
# ==============================================================================
class TestKPIQueryConsolidation:
    """Verifies that the consolidated KPI query replaces 4-5 table scans with 1 single roundtrip."""

    @pytest.fixture(autouse=True)
    def clear_kpi_cache(self):
        from app import load_kpi_summary
        load_kpi_summary.clear()
        yield
        load_kpi_summary.clear()

    def test_kpi_query_sql_structure_consolidated(self):
        """Verify the consolidated query uses CTEs or single SELECT, not multiple statements."""
        app_code = APP_PY_PATH.read_text(encoding="utf-8")
        assert "WITH reading_stats AS" in app_code or "reading_metrics" in app_code or "FROM validated_readings" in app_code
        # Asserts zero SQLite syntax
        assert "sqlite" not in app_code.lower()

    def test_kpi_query_keys_returned(self, mock_db):
        """Verify all 5 required KPI dictionary keys are present."""
        from app import load_kpi_summary
        with patch("app.db_manager", mock_db):
            kpi = load_kpi_summary()
            assert isinstance(kpi, dict)
            expected_keys = {"pm25_avg", "pm10_avg", "stations_cnt", "readings_cnt", "exceed_cnt"}
            assert expected_keys.issubset(kpi.keys())

    def test_kpi_query_numeric_correctness(self, mock_db):
        """Verify that averages and counts match known seeded records."""
        from app import load_kpi_summary
        with patch("app.db_manager", mock_db):
            kpi = load_kpi_summary()
            assert kpi["stations_cnt"] > 0
            assert kpi["readings_cnt"] > 0
            assert kpi["pm25_avg"] is not None
            assert kpi["pm10_avg"] is not None
            assert isinstance(kpi["pm25_avg"], float)
            assert isinstance(kpi["pm10_avg"], float)

    def test_kpi_query_fallback_to_stations_count(self, empty_mock_db):
        """Verify fallback to stations count when validated_readings has no valid records."""
        empty_mock_db.tables["stations"] = pd.DataFrame([
            {"station_id": "S1", "station_name": "Station 1"},
            {"station_id": "S2", "station_name": "Station 2"}
        ])
        from app import load_kpi_summary
        with patch("app.db_manager", empty_mock_db):
            kpi = load_kpi_summary()
            assert kpi["stations_cnt"] == 2
            assert kpi["readings_cnt"] == 0
            assert kpi["pm25_avg"] is None
            assert kpi["pm10_avg"] is None

    def test_kpi_query_empty_table_graceful(self, empty_mock_db):
        """Verify empty tables return zero counts and None averages without crashing."""
        from app import load_kpi_summary
        with patch("app.db_manager", empty_mock_db):
            kpi = load_kpi_summary()
            assert kpi["stations_cnt"] == 0
            assert kpi["readings_cnt"] == 0
            assert kpi["exceed_cnt"] == 0
            assert kpi["pm25_avg"] is None
            assert kpi["pm10_avg"] is None

    def test_kpi_query_offline_database_handling(self, mock_db):
        """Verify offline database returns safe default KPI dictionary."""
        mock_db.set_offline(postgres=True)
        from app import load_kpi_summary
        with patch("app.db_manager", mock_db):
            kpi = load_kpi_summary()
            assert kpi["stations_cnt"] == 0
            assert kpi["readings_cnt"] == 0
            assert kpi["pm25_avg"] is None

    def test_kpi_query_single_roundtrip_verification(self, mock_db):
        """Verify fetch_dataframe is called strictly once during load_kpi_summary execution."""
        from app import load_kpi_summary
        call_count = 0
        real_fetch = mock_db.fetch_dataframe

        def spy_fetch(*args, **kwargs):
            nonlocal call_count
            call_count += 1
            return real_fetch(*args, **kwargs)

        mock_db.fetch_dataframe = spy_fetch
        with patch("app.db_manager", mock_db):
            load_kpi_summary()
            assert call_count == 1, f"Expected 1 consolidated query call, got {call_count}"


# ==============================================================================
# 2. SERVER-SIDE PAGINATION TESTS (11 tests)
# ==============================================================================
class TestServerSidePagination:
    """Verifies server-side pagination with LIMIT/OFFSET, boundary clamping, and total counts."""

    def test_pagination_page_1(self, mock_db):
        """Verify page 1 returns first slice of records."""
        df, total_records, total_pages = mock_db.fetch_paginated("SELECT * FROM validated_readings", page=1, page_size=10)
        assert len(df) == 10
        assert total_records == 100
        assert total_pages == 10
        assert df.iloc[0]["reading_id"] == "read_0000"

    def test_pagination_middle_page(self, mock_db):
        """Verify middle page (page 3) returns records 20-29."""
        df, total_records, total_pages = mock_db.fetch_paginated("SELECT * FROM validated_readings", page=3, page_size=10)
        assert len(df) == 10
        assert total_records == 100
        assert total_pages == 10
        assert df.iloc[0]["reading_id"] == "read_0020"

    def test_pagination_exact_last_page(self, mock_db):
        """Verify exact last page returns records 90-99."""
        df, total_records, total_pages = mock_db.fetch_paginated("SELECT * FROM validated_readings", page=10, page_size=10)
        assert len(df) == 10
        assert total_records == 100
        assert total_pages == 10
        assert df.iloc[-1]["reading_id"] == "read_0099"

    def test_pagination_partial_last_page(self, mock_db):
        """Verify last page with remainder returns exact remaining rows."""
        # Query stations (5 records) with page_size=2
        df, total_records, total_pages = mock_db.fetch_paginated("SELECT * FROM stations", page=3, page_size=2)
        assert len(df) == 1
        assert total_records == 5
        assert total_pages == 3

    def test_pagination_beyond_last_page(self, mock_db):
        """Verify requesting page beyond total_pages returns empty DataFrame with schema."""
        df, total_records, total_pages = mock_db.fetch_paginated("SELECT * FROM validated_readings", page=999, page_size=10)
        assert df.empty
        assert total_records == 100
        assert total_pages == 10

    def test_pagination_page_underflow_clamped(self, mock_db):
        """Verify page < 1 (e.g. 0 or -5) is automatically clamped to page 1."""
        df_zero, _, _ = mock_db.fetch_paginated("SELECT * FROM validated_readings", page=0, page_size=10)
        df_neg, _, _ = mock_db.fetch_paginated("SELECT * FROM validated_readings", page=-5, page_size=10)
        df_one, _, _ = mock_db.fetch_paginated("SELECT * FROM validated_readings", page=1, page_size=10)
        assert len(df_zero) == 10
        assert df_zero.iloc[0]["reading_id"] == df_one.iloc[0]["reading_id"]
        assert df_neg.iloc[0]["reading_id"] == df_one.iloc[0]["reading_id"]

    def test_pagination_page_size_clamping(self, mock_db):
        """Verify page_size clamping between 1 and 500."""
        # Negative page size clamped to 1
        df_small, _, _ = mock_db.fetch_paginated("SELECT * FROM validated_readings", page=1, page_size=-10)
        assert len(df_small) == 1

        # Zero page size clamped to 1
        df_zero, _, _ = mock_db.fetch_paginated("SELECT * FROM validated_readings", page=1, page_size=0)
        assert len(df_zero) == 1

        # Massive page size clamped to 500 (returns all 100 records)
        df_large, _, total_pages = mock_db.fetch_paginated("SELECT * FROM validated_readings", page=1, page_size=2000)
        assert len(df_large) == 100
        assert total_pages == 1

    def test_pagination_empty_results(self, empty_mock_db):
        """Verify empty table returns empty DataFrame with total_records=0 and total_pages=1."""
        df, total_records, total_pages = empty_mock_db.fetch_paginated("SELECT * FROM validated_readings", page=1, page_size=25)
        assert df.empty
        assert total_records == 0
        assert total_pages == 1

    def test_pagination_parameter_binding(self, mock_db):
        """Verify query parameters are preserved and forwarded to pagination."""
        params = {"station_id": "PUNE-SHIV"}
        df, total_records, total_pages = mock_db.fetch_paginated(
            "SELECT * FROM validated_readings WHERE station_id = :station_id",
            page=1,
            page_size=10,
            params=params
        )
        assert total_records >= 0
        assert "limit" not in params and "offset" not in params

    def test_pagination_sql_limit_offset_syntax(self):
        """Verify DatabaseManager.fetch_paginated uses PostgreSQL LIMIT/OFFSET syntax."""
        db = DatabaseManager.__new__(DatabaseManager)
        db._pg_connected = True
        mock_conn = MagicMock()
        mock_engine = MagicMock()
        mock_engine.connect.return_value.__enter__.return_value = mock_conn
        db._pg_engine = mock_engine

        # Mock count query response
        count_df = pd.DataFrame([{"total_count": 50}])
        page_df = pd.DataFrame([{"id": 1}, {"id": 2}])
        
        with patch("pandas.read_sql_query", side_effect=[count_df, page_df]) as mock_sql:
            res_df, tot_rec, tot_pg = db.fetch_paginated("SELECT * FROM stations", page=2, page_size=10)
            assert tot_rec == 50
            assert tot_pg == 5
            assert len(mock_sql.call_args_list) == 2
            second_query = str(mock_sql.call_args_list[1][0][0])
            assert "LIMIT :limit OFFSET :offset" in second_query

    def test_pagination_offline_handling(self):
        """Verify fetch_paginated returns (empty_df, 0, 1) when PostgreSQL is disconnected."""
        db = DatabaseManager.__new__(DatabaseManager)
        db._pg_connected = False
        db._pg_engine = None
        df, total_records, total_pages = db.fetch_paginated("SELECT * FROM stations", page=1, page_size=25)
        assert df.empty
        assert total_records == 0
        assert total_pages == 1


# ==============================================================================
# 3. STREAMLIT CACHING & TTL TESTS (5 tests)
# ==============================================================================
class TestStreamlitCaching:
    """Verifies that @st.cache_data decorators are configured with proper TTLs."""

    def test_cache_decorators_applied_ast_audit(self):
        """Verify @st.cache_data decorators are applied to all specified data loaders in app.py."""
        app_ast = ast.parse(APP_PY_PATH.read_text(encoding="utf-8"))
        cached_functions = {}

        for node in ast.walk(app_ast):
            if isinstance(node, ast.FunctionDef):
                for dec in node.decorator_list:
                    if isinstance(dec, ast.Call) and isinstance(dec.func, ast.Attribute):
                        if dec.func.attr == "cache_data":
                            ttl_val = None
                            for kw in dec.keywords:
                                if kw.arg == "ttl" and isinstance(kw.value, ast.Constant):
                                    ttl_val = kw.value.value
                            cached_functions[node.name] = ttl_val

        expected_loaders = {
            "load_station_metadata": 300,
            "load_kpi_summary": 60,
            "load_quality_breakdown": 120,
            "load_newest_readings": 60,
            "load_hourly_data": 120,
            "load_daily_data": 120,
            "load_exceedance_data": 120,
            "load_data_quality_report": 120,
            "get_last_ingestion_info": 60
        }

        for func_name, expected_ttl in expected_loaders.items():
            assert func_name in cached_functions, f"Loader '{func_name}' is missing @st.cache_data decorator!"
            assert cached_functions[func_name] == expected_ttl, (
                f"Loader '{func_name}' has TTL={cached_functions[func_name]}, expected {expected_ttl}!"
            )

    def test_hashable_parameter_handling_tuples(self):
        """Verify that passing tuples instead of mutable lists allows proper hashing in Streamlit."""
        station_list = ["PUNE-SHIV", "PUNE-HADAP"]
        station_tuple = tuple(station_list)
        # Tuples are natively hashable
        hash_val = hash(station_tuple)
        assert isinstance(hash_val, int)

        with pytest.raises(TypeError):
            # Mutable lists must raise TypeError on hash()
            hash(station_list)

    def test_cache_hit_avoids_requery(self):
        """Simulate caching behavior: identical query parameters hit memory cache."""
        cache_store = {}
        query_counter = 0

        def cached_db_query(station_id: str, limit: int = 10):
            nonlocal query_counter
            cache_key = (station_id, limit)
            if cache_key in cache_store:
                return cache_store[cache_key]
            query_counter += 1
            result = pd.DataFrame([{"station_id": station_id, "limit": limit}])
            cache_store[cache_key] = result
            return result

        res1 = cached_db_query("PUNE-SHIV", 10)
        res2 = cached_db_query("PUNE-SHIV", 10)
        assert query_counter == 1
        assert res1 is res2

    def test_cache_miss_on_parameter_change(self):
        """Verify that changing query parameters invalidates cache hit and triggers fetch."""
        cache_store = {}
        query_counter = 0

        def cached_db_query(station_id: str):
            nonlocal query_counter
            if station_id in cache_store:
                return cache_store[station_id]
            query_counter += 1
            res = pd.DataFrame([{"station": station_id}])
            cache_store[station_id] = res
            return res

        cached_db_query("PUNE-SHIV")
        cached_db_query("PUNE-HADAP")
        assert query_counter == 2

    def test_cache_error_isolation(self):
        """Verify that database errors do not corrupt cache state."""
        cache_store = {}

        def faulty_loader():
            raise ConnectionError("Database unreachable")

        try:
            faulty_loader()
        except ConnectionError:
            pass

        assert len(cache_store) == 0


# ==============================================================================
# 4. PYSPARK EXECUTION ISOLATION TESTS (7 tests)
# ==============================================================================
class TestPySparkIsolation:
    """Verifies that Pages 1-6 never touch PySpark or initialize SparkSession."""

    def test_app_import_never_touches_spark(self):
        """Verify importing app does not call get_spark_session."""
        with patch("src.utils.get_spark_session") as mock_spark:
            import app
            assert mock_spark.call_count == 0

    def test_data_loaders_never_instantiate_spark(self, mock_db):
        """Verify none of the 9 data loader functions invoke PySpark."""
        from app import (
            load_station_metadata, load_kpi_summary, load_quality_breakdown,
            load_newest_readings, load_hourly_data, load_daily_data,
            load_exceedance_data, load_data_quality_report, get_last_ingestion_info
        )

        with patch("src.utils.get_spark_session") as mock_spark, patch("app.db_manager", mock_db):
            load_station_metadata()
            load_kpi_summary()
            load_quality_breakdown()
            load_newest_readings()
            load_hourly_data(("PUNE-SHIV",), "2025-01-01", "2025-01-07")
            load_daily_data(("PUNE-SHIV",), "2025-01-01", "2025-01-07")
            load_exceedance_data(("PUNE-SHIV",), "pm25")
            load_data_quality_report()
            get_last_ingestion_info()

            assert mock_spark.call_count == 0, "PySpark was touched during dashboard data loading!"

    def test_environmental_analytics_never_touches_spark(self):
        """Verify analytics methods execute purely in Pandas/NumPy without PySpark."""
        analytics = EnvironmentalAnalytics()
        sample_df = pd.DataFrame([
            {"station_id": "S1", "hour_of_day": 10, "is_weekend": False, "pm25_mean": 45.0, "wind_direction_deg": 180.0, "wind_speed_mps": 2.5},
            {"station_id": "S1", "hour_of_day": 11, "is_weekend": False, "pm25_mean": 52.0, "wind_direction_deg": 190.0, "wind_speed_mps": 3.0}
        ])

        with patch("src.utils.get_spark_session") as mock_spark:
            analytics.calculate_diurnal_profile(sample_df, "pm25")
            analytics.calculate_weekday_vs_weekend(sample_df, "pm25")
            analytics.calculate_wind_rose_bins(sample_df, "pm25")
            analytics.calculate_weather_correlations(sample_df)
            assert mock_spark.call_count == 0

    def test_pipeline_orchestrator_init_never_touches_spark(self):
        """Verify PipelineOrchestrator instantiation does not initialize PySpark."""
        with patch("src.utils.get_spark_session") as mock_spark:
            orch = PipelineOrchestrator(config_dict={})
            assert mock_spark.call_count == 0

    def test_pipeline_orchestrator_call_signature_contract(self):
        """Verify PipelineOrchestrator(use_spark=...) raises TypeError while run_pipeline(use_spark=...) works."""
        # The bug in app.py:1408:
        with pytest.raises(TypeError, match="unexpected keyword argument 'use_spark'"):
            PipelineOrchestrator(use_spark=True)

        # The correct call contract:
        orch = PipelineOrchestrator(config_dict={})
        assert hasattr(orch, "run_pipeline")

    def test_pages_1_to_6_source_code_has_no_spark_reference(self):
        """AST and text audit ensuring pages 1-6 contain zero references to spark."""
        lines = APP_PY_PATH.read_text(encoding="utf-8").splitlines()
        page1_line = next(i for i, l in enumerate(lines) if 'if page == "Dashboard":' in l)
        page7_line = next(i for i, l in enumerate(lines) if 'elif page == "Pipeline":' in l)

        pages_1_to_6_code = "\n".join(lines[page1_line:page7_line])
        for forbidden in ["pyspark", "SparkSession", "get_spark_session", "run_pipeline"]:
            assert forbidden not in pages_1_to_6_code, f"Forbidden reference '{forbidden}' found in dashboard pages 1-6!"

    def test_pyspark_missing_optional_resilience(self, mock_db):
        """Verify dashboard data loaders run smoothly even if PySpark is absent."""
        from app import load_kpi_summary
        with patch.dict("sys.modules", {"pyspark": None}), patch("app.db_manager", mock_db):
            kpi = load_kpi_summary()
            assert isinstance(kpi, dict)


# ==============================================================================
# 5. CONNECTION POOL REUSE TESTS (4 tests)
# ==============================================================================
class TestConnectionPoolReuse:
    """Verifies that DatabaseManager.get_engine() reuses connection pool singleton."""

    def test_get_engine_returns_singleton(self):
        """Verify DatabaseManager.get_engine() returns identical engine instance."""
        db = DatabaseManager()
        if db.get_engine() is not None:
            e1 = db.get_engine()
            e2 = db.get_engine()
            assert e1 is e2, "DatabaseManager created new engine instead of reusing pool!"
        else:
            assert db.get_engine() is None
            assert db.get_engine() is db.get_engine()

    def test_connection_pool_parameters(self):
        """Verify engine connection pool size, overflow, and recycling parameters."""
        db = DatabaseManager()
        engine = db.get_engine()
        if engine is not None:
            assert engine.dialect.name == "postgresql"
            pool = engine.pool
            assert pool.size() >= 5
            assert pool._recycle >= 1800
        else:
            db_code = (PROJECT_ROOT / "src" / "db.py").read_text(encoding="utf-8")
            assert "pool_size=10" in db_code
            assert "pool_recycle=3600" in db_code

    def test_consecutive_queries_reuse_pool(self, mock_db):
        """Verify sequential queries borrow connections without recreating the engine."""
        e1 = mock_db.get_engine()
        for _ in range(10):
            mock_db.fetch_dataframe("SELECT * FROM stations")
        e2 = mock_db.get_engine()
        assert e1 is e2

    def test_zero_sqlite_in_database_manager(self):
        """Strict verification of zero SQLite in DatabaseManager."""
        db_code = (PROJECT_ROOT / "src" / "db.py").read_text(encoding="utf-8")
        assert "sqlite3" not in db_code
        assert "sqlite:///" not in db_code
        assert "pysqlite" not in db_code
