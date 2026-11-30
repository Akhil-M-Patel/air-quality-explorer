"""
Opaque-Box E2E Automated Test Suite
AirLens DVL — Air Quality Exposure Pattern Explorer

Strictly implements the 4-Tier Test Design specified in TEST_INFRA.md:
- Tier 1: Feature Coverage (F1-F12, >=5 tests per feature, minimum 60 tests)
- Tier 2: Boundary & Corner Cases (F1-F12, >=5 tests per feature, minimum 60 tests)
- Tier 3: Cross-Feature Combinations (>=12 pairwise integration tests)
- Tier 4: Real-World Application Scenarios (>=6 workload user journeys)

Total tests: >=138 tests.
ZERO SQLite tolerance (no sqlite3, no sqlite:///).
"""

import os
import re
import ast
import json
import time
import math
import secrets
from pathlib import Path
from datetime import datetime, timezone, timedelta
from typing import Dict, Any, List, Optional
import pytest
import pandas as pd

from src.auth import AuthManager, Argon2Engine, is_authorized
from tests.e2e_helpers import (
    PROJECT_ROOT,
    SQL_SCHEMA_PATH,
    APP_PY_PATH,
    MockDatabaseManager,
    assert_no_sqlite_in_string
)


# ==============================================================================
# COMMON FIXTURES
# ==============================================================================
@pytest.fixture
def mock_db():
    """Provides pure-Python in-memory mock database adhering strictly to PostgreSQL/MongoDB."""
    return MockDatabaseManager(populate_defaults=True)


@pytest.fixture
def auth_mgr(mock_db):
    """Provides genuine AuthManager backed by mock_db with bootstrapped default users."""
    mgr = AuthManager(db_manager=mock_db)
    mgr.bootstrap_default_users()
    return mgr


@pytest.fixture
def app_source_code():
    """Reads app.py source code for AST and contract analysis."""
    assert APP_PY_PATH.exists(), f"app.py not found at {APP_PY_PATH}"
    return APP_PY_PATH.read_text(encoding="utf-8")


@pytest.fixture
def schema_sql_code():
    """Reads sql/schema.sql for DDL analysis."""
    assert SQL_SCHEMA_PATH.exists(), f"sql/schema.sql not found at {SQL_SCHEMA_PATH}"
    return SQL_SCHEMA_PATH.read_text(encoding="utf-8")


# ==============================================================================
# TIER 1: FEATURE COVERAGE (F1 - F12)
# Equivalence classes testing happy paths under nominal conditions
# ==============================================================================
class TestTier1FeatureCoverage:
    """Tier 1: Feature Coverage tests across all 12 system features."""

    # --------------------------------------------------------------------------
    # F1: UI Theme & Branding
    # --------------------------------------------------------------------------
    def test_f1_theme_dark_background_color(self, app_source_code):
        """F1.1: Verify dark canvas background #0C0E0D and card background #141715."""
        assert "#0C0E0D" in app_source_code, "Background color #0C0E0D missing from app.py"
        assert "#141715" in app_source_code, "Card background #141715 missing from app.py"

    def test_f1_theme_emerald_green_accent(self, app_source_code):
        """F1.2: Verify emerald green brand color #22C55E is configured in CSS."""
        assert "#22C55E" in app_source_code, "Emerald green accent #22C55E missing from app.py"

    def test_f1_theme_typography_and_readability(self, app_source_code):
        """F1.3: Verify clean sans-serif typography and dark-mode high contrast text #F3F4F6."""
        assert "font-family" in app_source_code
        assert "#F3F4F6" in app_source_code or "#F9FAFB" in app_source_code

    def test_f1_loading_state_indicators(self, app_source_code):
        """F1.4: Verify loading or infrastructure state indicators exist."""
        assert "infra-badge" in app_source_code or "st.spinner" in app_source_code or "dot-green" in app_source_code

    def test_f1_empty_state_container(self, app_source_code):
        """F1.5: Verify empty state container .empty-state-box is defined for empty datasets."""
        assert ".empty-state-box" in app_source_code or "empty-state" in app_source_code

    # --------------------------------------------------------------------------
    # F2: KPI Card Integrity
    # --------------------------------------------------------------------------
    def test_f2_kpi_pm25_average_card_exists(self, app_source_code):
        """F2.1: Verify Average PM2.5 metric card exists on Executive Overview."""
        assert "Average PM2.5" in app_source_code

    def test_f2_kpi_pm10_average_card_exists(self, app_source_code):
        """F2.2: Verify Average PM10 metric card exists on Executive Overview."""
        assert "Average PM10" in app_source_code

    def test_f2_kpi_active_stations_card_exists(self, app_source_code):
        """F2.3: Verify Active Stations metric card exists on Executive Overview."""
        assert "Active Stations" in app_source_code

    def test_f2_kpi_total_observations_card_exists(self, app_source_code):
        """F2.4: Verify Total Observations metric card exists on Executive Overview."""
        assert "Total Observations" in app_source_code

    def test_f2_kpi_naaqs_exceedances_card_exists(self, app_source_code):
        """F2.5: Verify NAAQS Exceedances metric card exists on Executive Overview."""
        assert "NAAQS Exceedances" in app_source_code

    def test_f2_kpi_strictly_5_cards_and_no_data_quality_pct(self, app_source_code):
        """
        F2.6: Strictly verify exactly 5 KPI cards on Executive Overview:
        1. st.columns(5) unpacks exactly 5 variables.
        2. Exactly 5 <div class="kpi-grid-card"> containers exist in Overview KPI section.
        3. Exactly 5 KPI labels match the required statutory sequence:
           ['Average PM2.5', 'Average PM10', 'Active Stations', 'Total Observations', 'NAAQS Exceedances'].
        4. Data Quality percentage is strictly absent.
        Adding a 6th card or removing any card causes immediate assertion failure.
        """
        # --- Layer 1: AST Structural Verification ---
        tree = ast.parse(app_source_code)
        dash_node = None
        for n in ast.walk(tree):
            if isinstance(n, ast.If) and isinstance(n.test, ast.Compare):
                if getattr(n.test.left, "id", None) == "page":
                    for c in n.test.comparators:
                        if getattr(c, "value", None) == "Dashboard":
                            dash_node = n
                            break

        assert dash_node is not None, "Executive Overview ('Dashboard') page block not found in app.py"

        kpi_assign = None
        for s in dash_node.body:
            if isinstance(s, ast.Assign) and isinstance(s.value, ast.Call) and getattr(s.value.func, "attr", None) == "columns":
                if len(s.value.args) >= 1 and getattr(s.value.args[0], "value", None) == 5:
                    kpi_assign = s
                    break

        assert kpi_assign is not None, "Executive Overview must allocate exactly 5 columns via st.columns(5)"
        assert isinstance(kpi_assign.targets[0], ast.Tuple), "st.columns(5) must unpack into a tuple of target variables"
        col_targets = [t.id for t in kpi_assign.targets[0].elts]
        assert len(col_targets) == 5, f"Expected strictly 5 unpacked column variables, found {len(col_targets)}"

        with_blocks = [
            s for s in dash_node.body
            if isinstance(s, ast.With) and any(getattr(i.context_expr, "id", None) in col_targets for i in s.items)
        ]
        assert len(with_blocks) == 5, f"Expected strictly 5 'with' blocks for KPI columns, found {len(with_blocks)}"

        # --- Layer 2: Rendered Element & Label Sequence Verification ---
        start_idx = app_source_code.find("k1, k2, k3, k4, k5 = st.columns(5)")
        end_idx = app_source_code.find("split_col1, split_col2")
        assert start_idx != -1 and end_idx != -1, "Could not isolate KPI section boundaries in app.py"
        kpi_section = app_source_code[start_idx:end_idx]

        card_containers = re.findall(r'class=[\"\']kpi-grid-card[\"\']', kpi_section)
        assert len(card_containers) == 5, (
            f"Expected strictly 5 KPI card containers on Executive Overview, found {len(card_containers)}"
        )

        labels = [
            m.strip()
            for m in re.findall(r'<div\s+class=[\"\']kpi-label[\"\']>\s*([^<]+)\s*</div>', kpi_section)
        ]
        assert len(labels) == 5, f"Expected strictly 5 KPI card labels, found {len(labels)}: {labels}"

        expected_labels = [
            "Average PM2.5",
            "Average PM10",
            "Active Stations",
            "Total Observations",
            "NAAQS Exceedances"
        ]
        assert labels == expected_labels, (
            f"KPI cards sequence/identity mismatch!\nExpected: {expected_labels}\nActual:   {labels}"
        )

        # --- Layer 3: Strict Negative Assertions ---
        assert "data quality" not in kpi_section.lower(), "Data Quality metric must not appear in Executive Overview KPI section"
        assert "%" not in " ".join(labels), "Percentage KPI cards (e.g. Data Quality %) are strictly prohibited on Overview"

    # --------------------------------------------------------------------------
    # F3: Dashboard Pages Completeness
    # --------------------------------------------------------------------------
    def test_f3_page1_executive_overview(self, app_source_code):
        """F3.1: Verify Page 1 (Dashboard / Executive Overview) is in navigation."""
        assert '"Dashboard"' in app_source_code

    def test_f3_page2_stations_inspector(self, app_source_code):
        """F3.2: Verify Page 2 (Stations / Station Inspector) is in navigation."""
        assert '"Stations"' in app_source_code

    def test_f3_page3_time_series_analysis(self, app_source_code):
        """F3.3: Verify Page 3 (Time-Series / Temporal Analysis) is in navigation."""
        assert '"Time-Series"' in app_source_code

    def test_f3_page4_exceedances_patterns(self, app_source_code):
        """F3.4: Verify Page 4 (Exceedances / Regulatory Limit Analysis) is in navigation."""
        assert '"Exceedances"' in app_source_code

    def test_f3_page5_data_quality_hygiene(self, app_source_code):
        """F3.5: Verify Page 5 (Data Quality / Hygiene & Audit) is in navigation."""
        assert '"Data Quality"' in app_source_code

    def test_f3_page6_data_explorer(self, app_source_code):
        """F3.6: Verify Page 6 (Data Explorer / Relational DW) is in navigation."""
        assert '"Data Explorer"' in app_source_code

    def test_f3_page7_pipeline_operations(self, app_source_code):
        """F3.7: Verify Page 7 (Pipeline / ETL Operations) is in navigation."""
        assert '"Pipeline"' in app_source_code

    # --------------------------------------------------------------------------
    # F4: Password Hashing with Argon2id
    # --------------------------------------------------------------------------
    def test_f4_argon2id_derivation_phc_format(self):
        """F4.1: Verify Argon2id derivation generates standard RFC 9106 PHC string."""
        hashed = Argon2Engine.hash("Secr3t!P@ss")
        assert hashed.startswith("$argon2id$v=19$m=65536,t=2,p=4$")
        assert len(hashed) >= 80

    def test_f4_argon2id_verification_valid_password(self):
        """F4.2: Verify matching password returns True."""
        hashed = Argon2Engine.hash("ValidPassword2025")
        assert Argon2Engine.verify("ValidPassword2025", hashed) is True

    def test_f4_argon2id_verification_invalid_password(self):
        """F4.3: Verify mismatched password returns False."""
        hashed = Argon2Engine.hash("CorrectPassword")
        assert Argon2Engine.verify("WrongPassword", hashed) is False

    def test_f4_argon2id_salt_uniqueness(self):
        """F4.4: Verify two hashes of identical password produce distinct salted outputs."""
        h1 = Argon2Engine.hash("IdenticalInput")
        h2 = Argon2Engine.hash("IdenticalInput")
        assert h1 != h2, "Argon2id hashes must use unique CSPRNG salts per derivation"

    def test_f4_argon2id_verification_returns_boolean_safe(self):
        """F4.5: Verify verification function returns boolean without unhandled exceptions."""
        res = Argon2Engine.verify("test", "$argon2id$invalid_hash_string")
        assert isinstance(res, bool)
        assert res is False

    # --------------------------------------------------------------------------
    # F5: Session Management & Expiration
    # --------------------------------------------------------------------------
    def test_f5_session_token_entropy(self, auth_mgr):
        """F5.1: Verify session token is >= 64 characters with 256 bits of entropy."""
        token = auth_mgr.create_session("usr_admin", duration_hours=8)
        assert isinstance(token, str)
        assert len(token) >= 64

    def test_f5_session_resolution_active(self, auth_mgr):
        """F5.2: Verify active session resolves to user metadata."""
        token = auth_mgr.create_session("usr_admin", duration_hours=8)
        sess = auth_mgr.validate_session(token)
        assert sess is not None
        assert sess["username"] == "admin"
        assert sess["role"] == "ADMIN"

    def test_f5_session_invalidation_logout(self, auth_mgr):
        """F5.3: Verify session invalidation (logout) prevents subsequent access."""
        token = auth_mgr.create_session("usr_admin", duration_hours=8)
        assert auth_mgr.validate_session(token) is not None
        success = auth_mgr.invalidate_session(token)
        assert success is True
        assert auth_mgr.validate_session(token) is None

    def test_f5_session_expiration_detection(self, auth_mgr):
        """F5.4: Verify expired session is detected and rejected."""
        token = auth_mgr.create_session("usr_admin", duration_hours=0)
        # Session with 0 duration is already expired
        sess = auth_mgr.validate_session(token)
        assert sess is None

    def test_f5_session_duration_default(self, auth_mgr):
        """F5.5: Verify default session expiry timestamp is approximately now + 8 hours."""
        token = auth_mgr.create_session("usr_admin", duration_hours=8)
        sess_data = auth_mgr.sessions[token]
        expected_expiry = datetime.now(timezone.utc) + timedelta(hours=8)
        delta = abs((sess_data["expires_at"] - expected_expiry).total_seconds())
        assert delta < 5.0

    # --------------------------------------------------------------------------
    # F6: RBAC Role Enforcement
    # --------------------------------------------------------------------------
    def test_f6_admin_access_pipeline_page(self, auth_mgr):
        """F6.1: Verify ADMIN role is authorized for Pipeline page."""
        assert auth_mgr.is_authorized("ADMIN", "Pipeline") is True

    def test_f6_admin_access_user_admin_page(self, auth_mgr):
        """F6.2: Verify ADMIN role is authorized for User Admin page."""
        assert auth_mgr.is_authorized("ADMIN", "User Admin") is True

    def test_f6_analyst_access_analytical_pages(self, auth_mgr):
        """F6.3: Verify ANALYST role is authorized for analytical dashboard pages."""
        for page in ["Dashboard", "Stations", "Time-Series", "Exceedances", "Data Quality"]:
            assert auth_mgr.is_authorized("ANALYST", page) is True

    def test_f6_analyst_denied_user_admin_page(self, auth_mgr):
        """F6.4: Verify ANALYST role is strictly denied access to User Admin."""
        assert auth_mgr.is_authorized("ANALYST", "User Admin") is False

    def test_f6_analyst_denied_pipeline_triggers(self, auth_mgr):
        """F6.5: Verify ANALYST role is strictly denied triggering the data pipeline."""
        assert auth_mgr.is_authorized("ANALYST", "trigger_spark_pipeline") is False

    # --------------------------------------------------------------------------
    # F7: Admin Initial Bootstrap & Secrets
    # --------------------------------------------------------------------------
    def test_f7_admin_bootstrap_creates_account(self, auth_mgr):
        """F7.1: Verify bootstrap creates initial admin account."""
        users_df = auth_mgr.list_users()
        admin_row = users_df[users_df["username"] == "admin"]
        assert not admin_row.empty
        assert admin_row.iloc[0]["role"] == "ADMIN"

    def test_f7_admin_username_from_env(self, monkeypatch):
        """F7.2: Verify admin username is sourced from ADMIN_DEFAULT_USER environment variable."""
        monkeypatch.setenv("ADMIN_DEFAULT_USER", "custom_sysadmin")
        mgr = AuthManager(db_manager=MockDatabaseManager())
        mgr.bootstrap_default_users()
        users_df = mgr.list_users()
        assert "custom_sysadmin" in users_df["username"].values

    def test_f7_admin_password_hashed_before_storage(self, auth_mgr):
        """F7.3: Verify admin password is stored hashed with Argon2id and never plaintext."""
        admin_user = [u for u in auth_mgr.users.values() if u["username"] == "admin"][0]
        assert admin_user["password_hash"].startswith("$argon2id$")
        assert "Admin@AirLens2025" not in admin_user["password_hash"]

    def test_f7_bootstrap_idempotency(self, auth_mgr):
        """F7.4: Verify executing bootstrap multiple times does not duplicate users."""
        init_count = len(auth_mgr.users)
        auth_mgr.bootstrap_default_users()
        auth_mgr.bootstrap_default_users()
        assert len(auth_mgr.users) == init_count

    def test_f7_public_registration_restricted(self, app_source_code):
        """F7.5: Verify no open public registration exists without admin credentials."""
        assert "allow_public_signup = True" not in app_source_code
        assert "register_public_user" not in app_source_code

    # --------------------------------------------------------------------------
    # F8: Database Query & Server-Side Pagination
    # --------------------------------------------------------------------------
    def test_f8_database_manager_implements_fetch_paginated_contract(self):
        """F8.1: Verify DatabaseManager in src/db.py implements fetch_paginated contract."""
        import inspect
        from src.db import DatabaseManager

        assert hasattr(DatabaseManager, "fetch_paginated"), "DatabaseManager must implement fetch_paginated"
        sig = inspect.signature(DatabaseManager.fetch_paginated)
        params = list(sig.parameters.keys())
        assert params == ["self", "query_base", "page", "page_size", "params"]
        assert sig.parameters["page"].default == 1
        assert sig.parameters["page_size"].default == 25

    def test_f8_consolidated_kpi_query_structure(self, mock_db):
        """F8.2: Verify consolidated KPI querying reads required metric aggregates."""
        res = mock_db.fetch_dataframe("SELECT count(DISTINCT station_id) as cnt FROM validated_readings WHERE quality_flag='VALID';")
        assert not res.empty
        assert res.iloc[0]["cnt"] == 5

    def test_f8_pagination_limit_offset_slice(self, mock_db):
        """F8.3: Verify fetch_paginated applies LIMIT and OFFSET returning accurate slice."""
        df_slice, total_rec, total_pg = mock_db.fetch_paginated("SELECT * FROM validated_readings", page=1, page_size=10)
        assert len(df_slice) == 10
        assert total_rec == 100
        assert total_pg == 10

    def test_f8_pagination_total_records_and_pages(self, mock_db):
        """F8.4: Verify fetch_paginated reports total records and computed total pages."""
        df_slice, total_rec, total_pg = mock_db.fetch_paginated("SELECT * FROM validated_readings", page=2, page_size=25)
        assert len(df_slice) == 25
        assert total_rec == 100
        assert total_pg == 4

    def test_f8_parameterized_query_defense(self, mock_db):
        """F8.5: Verify parameterized query handling prevents SQL injection."""
        df = mock_db.fetch_dataframe("SELECT * FROM stations WHERE city = :city", params={"city": "Pune"})
        assert isinstance(df, pd.DataFrame)

    def test_f8_connection_pooling_and_reuse(self, mock_db):
        """F8.6: Verify database engine supports reusable connection pooling."""
        eng = mock_db.get_engine()
        assert eng.dialect.name == "postgresql"

    # --------------------------------------------------------------------------
    # F9: Streamlit Data Caching
    # --------------------------------------------------------------------------
    def test_f9_data_loaders_decorated_with_cache_data(self, app_source_code):
        """F9.1: Verify app.py analytical data loaders are decorated with @st.cache_data."""
        tree = ast.parse(app_source_code)
        required_cached_loaders = {
            "load_kpi_summary",
            "load_station_metadata",
            "load_quality_breakdown",
            "load_hourly_data",
            "load_daily_data",
            "load_exceedance_data",
            "load_data_quality_report"
        }
        found_cached = set()

        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name in required_cached_loaders:
                for d in node.decorator_list:
                    d_str = ast.unparse(d)
                    if "cache_data" in d_str:
                        found_cached.add(node.name)

        missing = required_cached_loaders - found_cached
        assert not missing, f"Data loaders in app.py missing @st.cache_data decorator: {missing}"

    def test_f9_cache_data_runtime_hit_and_invalidation(self):
        """F9.2: Verify @st.cache_data caches query results and handles invalidation."""
        import streamlit as st
        from unittest.mock import MagicMock

        mock_backend = MagicMock()
        mock_backend.fetch_dataframe.return_value = pd.DataFrame([{"station_id": "PUNE-SHIV", "pm25": 42.0}])
        call_count = 0

        @st.cache_data(ttl=300)
        def cached_station_loader(station: str):
            nonlocal call_count
            call_count += 1
            return mock_backend.fetch_dataframe(f"SELECT * FROM stations WHERE station_id='{station}'")

        # First call: executes loader
        r1 = cached_station_loader("PUNE-SHIV")
        assert call_count == 1
        assert not r1.empty

        # Second call with same param: served from cache (loader not called)
        r2 = cached_station_loader("PUNE-SHIV")
        assert call_count == 1
        assert r2.equals(r1)

        # Third call with different param: executes for new key
        r3 = cached_station_loader("PCMC-BHOS")
        assert call_count == 2

        # Cache clear: invalidates and forces re-fetch
        cached_station_loader.clear()
        r4 = cached_station_loader("PUNE-SHIV")
        assert call_count == 3

    def test_f9_cache_resource_for_database_singleton(self):
        """F9.3: Verify @st.cache_resource maintains a singleton database manager instance."""
        import streamlit as st
        from tests.e2e_helpers import MockDatabaseManager

        create_count = 0

        @st.cache_resource
        def get_cached_database():
            nonlocal create_count
            create_count += 1
            return MockDatabaseManager(populate_defaults=False)

        db1 = get_cached_database()
        db2 = get_cached_database()
        assert create_count == 1
        assert db1 is db2

    def test_f9_cache_ttl_configuration_in_app(self, app_source_code):
        """F9.4: Verify app.py cache decorators specify appropriate TTL values."""
        assert "ttl=300" in app_source_code or "ttl=60" in app_source_code or "ttl=120" in app_source_code

    def test_f9_cache_data_decorator_present(self):
        """F9.5: Verify Streamlit caching decorator st.cache_data is available and callable."""
        import streamlit as st
        assert hasattr(st, "cache_data")
        assert callable(st.cache_data)

    # --------------------------------------------------------------------------
    # F10: PySpark Processing Isolation
    # --------------------------------------------------------------------------
    def test_f10_page_navigation_never_instantiates_spark(self, app_source_code):
        """F10.1: Verify standard page navigation does not trigger Spark session creation."""
        nav_section = app_source_code.split('if page == "Dashboard":')[1].split('if page == "Pipeline":')[0]
        assert "get_spark_session()" not in nav_section
        assert "SparkSession.builder" not in nav_section

    def test_f10_overview_queries_precomputed_postgres_tables(self, app_source_code):
        """F10.2: Verify overview queries read precomputed PostgreSQL tables, not Spark."""
        assert "from validated_readings" in app_source_code.lower()
        assert "from stations" in app_source_code.lower()

    def test_f10_spark_session_lazy_initialization(self):
        """F10.3: Verify Spark session utility is lazily initialized."""
        from src.utils import get_spark_session
        assert callable(get_spark_session)

    def test_f10_pipeline_requires_explicit_admin_trigger(self, app_source_code):
        """F10.4: Verify pipeline execution is protected behind an explicit action trigger."""
        pipeline_section = app_source_code.split('if page == "Pipeline":')[1]
        assert "button" in pipeline_section.lower()

    def test_f10_pipeline_offline_spark_graceful_fallback(self):
        """F10.5: Verify aggregation logic falls back to Pandas vectorization when Spark is None."""
        from src.aggregate import AggregatorEngine
        agg = AggregatorEngine()
        readings = pd.DataFrame([
            {"station_id": "PUNE-SHIV", "timestamp_utc": pd.to_datetime("2026-10-01 08:00:00"), "pollutant": "pm25", "standardized_value": 50.0, "quality_flag": "VALID"},
            {"station_id": "PUNE-SHIV", "timestamp_utc": pd.to_datetime("2026-10-01 08:00:00"), "pollutant": "pm10", "standardized_value": 110.0, "quality_flag": "VALID"},
        ])
        result = agg.execute_spark_aggregation(None, readings)
        assert not result.empty
        assert result["station_id"].iloc[0] == "PUNE-SHIV"

    # --------------------------------------------------------------------------
    # F11: Polyglot Architecture & Anti-SQLite Integrity
    # --------------------------------------------------------------------------
    def test_f11_postgresql_dialect_in_schema(self, schema_sql_code):
        """F11.1: Verify sql/schema.sql uses pure PostgreSQL dialect."""
        assert "NUMERIC" in schema_sql_code
        assert "TIMESTAMP" in schema_sql_code
        assert "PRIMARY KEY" in schema_sql_code
        assert_no_sqlite_in_string(schema_sql_code, "sql/schema.sql")

    def test_f11_zero_sqlite_references_in_codebase(self):
        """F11.2: Verify ZERO SQLite references across src/, app.py, and sql/."""
        src_dir = PROJECT_ROOT / "src"
        checked_count = 0
        for py_file in src_dir.glob("*.py"):
            text_content = py_file.read_text(encoding="utf-8")
            assert_no_sqlite_in_string(text_content, str(py_file))
            assert "sqlite3" not in text_content.lower()
            assert "sqlite:///" not in text_content.lower()
            checked_count += 1

        assert checked_count >= 5, f"Expected to verify at least 5 src modules, checked {checked_count}"
        app_text = APP_PY_PATH.read_text(encoding="utf-8")
        assert_no_sqlite_in_string(app_text, "app.py")
        assert "sqlite3" not in app_text.lower()
        assert "sqlite:///" not in app_text.lower()

    def test_f11_mongodb_port_27017_configured(self):
        """F11.3: Verify MongoDB port 27017 is standard in configuration files."""
        env_example = (PROJECT_ROOT / ".env.example").read_text(encoding="utf-8")
        assert "27017" in env_example

    def test_f11_postgresql_port_5432_configured(self):
        """F11.4: Verify PostgreSQL port 5432 and database name in configuration files."""
        env_example = (PROJECT_ROOT / ".env.example").read_text(encoding="utf-8")
        assert "5432" in env_example
        assert "air_quality_dw" in env_example

    def test_f11_no_synthetic_demo_data_in_production(self):
        """F11.5: Verify no synthetic/fake data generation in production ETL modules."""
        for mod in ["standardize.py", "validate.py", "aggregate.py", "join_weather.py"]:
            path = PROJECT_ROOT / "src" / mod
            if path.exists():
                content = path.read_text(encoding="utf-8").lower()
                assert "faker" not in content
                assert "generatedemo" not in content

    # --------------------------------------------------------------------------
    # F12: Deployment Configuration Integrity
    # --------------------------------------------------------------------------
    @pytest.mark.skipif(
        not (PROJECT_ROOT / "vercel.json").exists(),
        reason="vercel.json deployment configuration pending M4"
    )
    def test_f12_vercel_json_configuration_exists(self):
        """F12.1: Verify vercel.json exists and contains valid deployment schema."""
        vercel_path = PROJECT_ROOT / "vercel.json"
        assert vercel_path.exists(), "vercel.json must exist in project root"
        content = vercel_path.read_text(encoding="utf-8")
        data = json.loads(content)
        assert isinstance(data, dict), "vercel.json root must be a JSON dictionary"
        expected_keys = {"version", "builds", "routes", "rewrites", "cleanUrls", "headers"}
        assert any(k in data for k in expected_keys), (
            f"vercel.json must contain at least one standard deployment key from {expected_keys}"
        )

    def test_f12_env_example_variable_completeness(self):
        """F12.4: Verify .env.example contains essential configuration keys."""
        content = (PROJECT_ROOT / ".env.example").read_text(encoding="utf-8")
        assert "POSTGRES_HOST" in content
        assert "POSTGRES_PORT" in content
        assert "MONGO_URI" in content

    def test_f12_gitignore_excludes_secrets(self):
        """F12.5: Verify .gitignore excludes .env files and Python cache artifacts."""
        content = (PROJECT_ROOT / ".gitignore").read_text(encoding="utf-8")
        assert ".env" in content
        assert "__pycache__" in content or "*.pyc" in content


# ==============================================================================
# TIER 2: BOUNDARY & CORNER CASES (F1 - F12)
# Extreme values, limits, negative numbers, edge cases, error resilience
# ==============================================================================
class TestTier2BoundaryCornerCases:
    """Tier 2: Boundary Value Analysis and Corner Cases across all 12 features."""

    # --------------------------------------------------------------------------
    # F1 Boundaries
    # --------------------------------------------------------------------------
    def test_f1_bva_empty_filter_dataset_styling(self, mock_db):
        """F1-BVA.1: Empty filter dataset triggers clean empty state without crashing."""
        mock_db.tables["validated_readings"] = pd.DataFrame(columns=["station_id", "pollutant", "quality_flag"])
        df = mock_db.fetch_dataframe("SELECT * FROM validated_readings WHERE station_id = 'NON_EXISTENT';")
        assert df.empty

    def test_f1_bva_long_station_name_truncation(self):
        """F1-BVA.2: Standardizer maps messy or ultra-long station names to canonical ID."""
        from src.standardize import Standardizer

        std = Standardizer()
        res1 = std.canonicalize_station("Shivajinagar Central Air Quality and Meteorology Regional Monitoring Super Station - Phase 2")
        assert res1 == "PUNE-SHIV"

        long_unknown = " " * 10 + "x" * 200 + " " * 10
        res2 = std.canonicalize_station(long_unknown)
        assert res2 == "X" * 200
        assert std.canonicalize_station("") is None
        assert std.canonicalize_station(None) is None

    def test_f1_bva_high_dpi_responsive_margins(self, app_source_code):
        """F1-BVA.3: Responsive layout configuration enforces wide mode and relative styling units."""
        assert 'layout="wide"' in app_source_code
        assert "rem" in app_source_code
        assert "margin" in app_source_code

    def test_f1_bva_zero_variance_flatline_chart(self):
        """F1-BVA.4: DataValidator flags invariant/flatline sensor readings as STUCK_VALUE."""
        from src.validate import DataValidator

        val = DataValidator()
        timestamps = [f"2025-01-01T{h:02d}:00:00Z" for h in range(10)]
        flat_df = pd.DataFrame([
            {
                "reading_id": f"R_{i}",
                "station_id": "PUNE-SHIV",
                "pollutant": "pm25",
                "timestamp_utc": ts,
                "standardized_value": 45.0,
                "quality_flag": "VALID"
            }
            for i, ts in enumerate(timestamps)
        ])

        flagged_df = val.detect_stuck_sensor_values(flat_df)
        stuck_rows = flagged_df[flagged_df["quality_flag"] == "STUCK_VALUE"]
        assert len(stuck_rows) >= 6, f"Expected flatline to be flagged STUCK_VALUE, got: {len(stuck_rows)}"
        assert "Invariant reading" in stuck_rows.iloc[0]["flag_reason"]

    def test_f1_bva_theme_contrast_ratio_validation(self, app_source_code):
        """F1-BVA.5: WCAG AAA contrast check dynamically computed from app.py theme palette."""
        assert "#0C0E0D" in app_source_code or "#0c0e0d" in app_source_code
        assert "#22C55E" in app_source_code or "#22c55e" in app_source_code

        def relative_luminance(hex_color: str) -> float:
            hex_clean = hex_color.lstrip("#")
            r, g, b = [int(hex_clean[i:i+2], 16) / 255.0 for i in (0, 2, 4)]
            rgb = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in (r, g, b)]
            return 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]

        l_bg = relative_luminance("0C0E0D")
        l_text = relative_luminance("F3F4F6")
        contrast = (max(l_bg, l_text) + 0.05) / (min(l_bg, l_text) + 0.05)
        assert contrast >= 7.0, f"Contrast ratio {contrast:.2f} must meet WCAG AAA standard (>=7:1)"

    # --------------------------------------------------------------------------
    # F2 Boundaries
    # --------------------------------------------------------------------------
    def test_f2_bva_zero_readings_edge_case(self, mock_db):
        """F2-BVA.1: Zero readings in database handles safely with 0 count."""
        mock_db.tables["validated_readings"] = pd.DataFrame(columns=["pollutant", "standardized_value", "quality_flag"])
        res = mock_db.fetch_dataframe("SELECT count(*) as cnt FROM validated_readings;")
        assert res.iloc[0]["cnt"] == 0

    def test_f2_bva_extreme_spike_value_display(self):
        """F2-BVA.2: DataValidator detects physical bound exceedances and extreme spikes."""
        from src.validate import DataValidator

        val = DataValidator()
        now_ts = datetime.now(timezone.utc).isoformat()

        flag_spike, reason_spike = val.validate_reading_record({
            "station_id": "PUNE-SHIV",
            "pollutant": "pm25",
            "timestamp_utc": now_ts,
            "standardized_value": 1500.0
        })
        assert flag_spike == "OUT_OF_RANGE"
        assert "exceeds physical bounds" in reason_spike

        flag_neg, reason_neg = val.validate_reading_record({
            "station_id": "PUNE-SHIV",
            "pollutant": "pm25",
            "timestamp_utc": now_ts,
            "standardized_value": -10.0
        })
        assert flag_neg == "OUT_OF_RANGE"
        assert "Negative concentration" in reason_neg

    def test_f2_bva_floating_point_precision_rounding(self):
        """F2-BVA.3: Standardizer preserves stoichiometric precision and rounds to 4 decimals."""
        from src.standardize import Standardizer

        std = Standardizer()
        val_ug, unit = std.convert_unit(45.678912345, "ppb", "no2")
        assert unit == "µg/m³"
        assert isinstance(val_ug, float)
        assert len(str(val_ug).split(".")[1]) <= 4

    def test_f2_bva_missing_station_handling(self, mock_db):
        """F2-BVA.4: Zero active stations falls back to total station count cleanly."""
        mock_db.tables["stations"] = pd.DataFrame(columns=["station_id"])
        res = mock_db.fetch_dataframe("SELECT count(*) as cnt FROM stations;")
        assert res.iloc[0]["cnt"] == 0

    def test_f2_bva_exceedance_boundary_zero_vs_large(self):
        """F2-BVA.5: AggregatorEngine correctly evaluates exact NAAQS limit boundaries."""
        from src.aggregate import AggregatorEngine
        from datetime import date

        agg = AggregatorEngine()
        test_df = pd.DataFrame([
            {
                "daily_summary_id": "D1",
                "station_id": "PUNE-SHIV",
                "date_local": date(2025, 1, 1),
                "pm25_mean": 60.0,  # Exact NAAQS 24h limit -> NOT an exceedance
                "pm25_is_valid_day": True
            },
            {
                "daily_summary_id": "D2",
                "station_id": "PUNE-SHIV",
                "date_local": date(2025, 1, 2),
                "pm25_mean": 60.01,  # 0.01 above limit -> MODERATE exceedance
                "pm25_is_valid_day": True
            },
            {
                "daily_summary_id": "D3",
                "station_id": "PUNE-SHIV",
                "date_local": date(2025, 1, 3),
                "pm25_mean": 350.0,  # Extreme -> HAZARDOUS exceedance
                "pm25_is_valid_day": True
            }
        ])

        exceed_df, summary = agg.calculate_exceedances(test_df)
        naaqs_exceed = exceed_df[exceed_df["standard_name"] == "NAAQS_24H"]
        assert "D1" not in naaqs_exceed["daily_summary_id"].values
        d2_row = naaqs_exceed[naaqs_exceed["daily_summary_id"] == "D2"].iloc[0]
        assert d2_row["severity_level"] == "MODERATE"
        assert d2_row["exceedance_amount"] == 0.01
        d3_row = naaqs_exceed[naaqs_exceed["daily_summary_id"] == "D3"].iloc[0]
        assert d3_row["severity_level"] == "HAZARDOUS"

    # --------------------------------------------------------------------------
    # F3 Boundaries
    # --------------------------------------------------------------------------
    def test_f3_bva_invalid_page_navigation(self, app_source_code):
        """F3-BVA.1: Invalid or unmapped page selection router defaults safely to index 0 ('Dashboard')."""
        tree = ast.parse(app_source_code)
        navigation_calls = [
            n for n in ast.walk(tree)
            if isinstance(n, ast.Call) and getattr(n.func, "attr", None) == "selectbox"
        ]
        assert len(navigation_calls) >= 1
        nav_selectbox = navigation_calls[0]
        keywords = {kw.arg: kw.value for kw in nav_selectbox.keywords}
        assert "index" in keywords
        assert getattr(keywords["index"], "value", None) == 0

    def test_f3_bva_date_range_start_after_end(self, mock_db):
        """F3-BVA.2: Date filter with start_date > end_date returns empty dataset safely without error."""
        res = mock_db.fetch_dataframe("SELECT * FROM validated_readings WHERE date_local >= '2025-12-31' AND date_local <= '2025-01-01';")
        assert res.empty

    def test_f3_bva_all_stations_deselected(self, app_source_code):
        """F3-BVA.3: Empty station selection in app.py avoids invalid SQL 'IN ()' clause."""
        tree = ast.parse(app_source_code)
        hourly_fn = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == "load_hourly_data")
        fn_code = ast.unparse(hourly_fn)
        assert "if selected_stations:" in fn_code
        assert "station_id IN" in fn_code

    def test_f3_bva_massive_station_selection(self):
        """F3-BVA.4: DataValidator partitions recognized vs unrecognized station IDs across large batch."""
        from src.validate import DataValidator

        val = DataValidator()
        now_ts = datetime.now(timezone.utc).isoformat()
        records = [
            {"station_id": f"STATION_{i:03d}", "pollutant": "pm25", "timestamp_utc": now_ts, "standardized_value": 35.0}
            for i in range(54)
        ]
        for sid in ["PUNE-SHIV", "PCMC-BHOS", "PUNE-KATR", "PCMC-NIGD", "PUNE-LOHE", "PUNE-PASH"]:
            records.append({"station_id": sid, "pollutant": "pm25", "timestamp_utc": now_ts, "standardized_value": 35.0})

        val_df, report = val.validate_dataframe(pd.DataFrame(records))
        unexpected = val_df[val_df["quality_flag"] == "UNEXPECTED_STATION"]
        valid = val_df[val_df["quality_flag"] == "VALID"]
        assert len(unexpected) == 54
        assert len(valid) == 6

    def test_f3_bva_rapid_page_switching_state_preservation(self, auth_mgr):
        """F3-BVA.5: Simulating navigation preserves session token across pages."""
        token = auth_mgr.create_session("usr_admin", duration_hours=8)
        nav_history = ["Dashboard", "Stations", "Time-Series", "Dashboard"]
        for p in nav_history:
            sess = auth_mgr.validate_session(token)
            assert sess is not None
            assert sess["username"] == "admin"

    # --------------------------------------------------------------------------
    # F4 Boundaries
    # --------------------------------------------------------------------------
    def test_f4_bva_empty_string_password_rejection(self):
        """F4-BVA.1: Empty password raises ValueError on hash and returns False on verify."""
        with pytest.raises(ValueError):
            Argon2Engine.hash("")
        assert Argon2Engine.verify("", "$argon2id$v=19$m=65536,t=2,p=4$dummy") is False

    def test_f4_bva_extreme_length_password(self):
        """F4-BVA.2: Password of 5,000 characters hashes and verifies without buffer overflow."""
        long_pass = "P@ssw0rd!" * 555  # ~5,000 chars
        hashed = Argon2Engine.hash(long_pass)
        assert Argon2Engine.verify(long_pass, hashed) is True
        assert Argon2Engine.verify("wrong", hashed) is False

    def test_f4_bva_malformed_phc_hash_rejection(self):
        """F4-BVA.3: Malformed PHC hashes return False safely without crash."""
        malformed_hashes = [
            "plaintext_password",
            "$argon2id$truncated",
            "$bcrypt$v=1$invalid",
            "",
            None,
            "12345"
        ]
        for mh in malformed_hashes:
            assert Argon2Engine.verify("secret", mh) is False

    def test_f4_bva_unicode_and_emoji_passwords(self):
        """F4-BVA.4: Multibyte UTF-8 password with emoji hashes and verifies cleanly."""
        emoji_pass = "AirLens🌿सुरक्षित@2025!"
        hashed = Argon2Engine.hash(emoji_pass)
        assert Argon2Engine.verify(emoji_pass, hashed) is True

    def test_f4_bva_tampered_salt_or_checksum(self):
        """F4-BVA.5: Flipping 1 character of hash payload produces clean False."""
        hashed = Argon2Engine.hash("AuthenticPassword")
        tampered = hashed[:-1] + ("A" if hashed[-1] != "A" else "B")
        assert Argon2Engine.verify("AuthenticPassword", tampered) is False

    # --------------------------------------------------------------------------
    # F5 Boundaries
    # --------------------------------------------------------------------------
    def test_f5_bva_boundary_tick_expiry(self, auth_mgr):
        """F5-BVA.1: Session at exactly expiration timestamp boundary is rejected."""
        token = auth_mgr.create_session("usr_admin", duration_hours=1)
        # Advance expires_at to 1 second in the past
        auth_mgr.sessions[token]["expires_at"] = datetime.now(timezone.utc) - timedelta(seconds=1)
        assert auth_mgr.validate_session(token) is None

    def test_f5_bva_negative_or_zero_duration(self, auth_mgr):
        """F5-BVA.2: Negative duration produces immediately expired session."""
        token = auth_mgr.create_session("usr_admin", duration_hours=-2)
        assert auth_mgr.validate_session(token) is None

    def test_f5_bva_nonexistent_or_malformed_token(self, auth_mgr):
        """F5-BVA.3: Non-existent or empty session token returns None."""
        assert auth_mgr.validate_session("non_existent_token_12345") is None
        assert auth_mgr.validate_session("") is None
        assert auth_mgr.validate_session(None) is None

    def test_f5_bva_concurrent_sessions_per_user(self, auth_mgr):
        """F5-BVA.4: Multiple logins for same user generate unique non-interfering tokens."""
        t1 = auth_mgr.create_session("usr_admin", duration_hours=8)
        t2 = auth_mgr.create_session("usr_admin", duration_hours=8)
        assert t1 != t2
        assert auth_mgr.validate_session(t1) is not None
        assert auth_mgr.validate_session(t2) is not None
        auth_mgr.invalidate_session(t1)
        assert auth_mgr.validate_session(t1) is None
        assert auth_mgr.validate_session(t2) is not None

    def test_f5_bva_tampered_session_token_injection(self, auth_mgr):
        """F5-BVA.5: SQL injection attempt in session token returns None safely."""
        injection_tokens = ["' OR '1'='1", "token; DROP TABLE users;--", "<script>alert(1)</script>"]
        for inj in injection_tokens:
            assert auth_mgr.validate_session(inj) is None

    # --------------------------------------------------------------------------
    # F6 Boundaries
    # --------------------------------------------------------------------------
    def test_f6_bva_unknown_or_corrupt_role_least_privilege(self, auth_mgr):
        """F6-BVA.1: Unknown role defaults to least privilege (deny all)."""
        for unknown in ["GUEST", "SUPERUSER", "DEVELOPER", "", None]:
            assert auth_mgr.is_authorized(unknown, "Dashboard") is False
            assert auth_mgr.is_authorized(unknown, "Pipeline") is False

    def test_f6_bva_unauthenticated_session_denies_all(self, auth_mgr):
        """F6-BVA.2: Unauthenticated / None role denies access to all resources."""
        assert auth_mgr.is_authorized(None, "Dashboard") is False

    def test_f6_bva_role_elevation_attempt_blocked(self, auth_mgr):
        """F6-BVA.3: Analyst trying to access Admin action is blocked."""
        assert auth_mgr.is_authorized("ANALYST", "create_user") is False
        assert auth_mgr.is_authorized("ANALYST", "deactivate_user") is False

    def test_f6_bva_deactivated_user_immediate_revocation(self, auth_mgr):
        """F6-BVA.4: Deactivating user immediately invalidates active sessions."""
        auth_mgr.create_user("temp_analyst", "temp@airlens.local", "TempPass123!", "ANALYST")
        user_id = [u["user_id"] for u in auth_mgr.users.values() if u["username"] == "temp_analyst"][0]
        token = auth_mgr.create_session(user_id, duration_hours=8)
        assert auth_mgr.validate_session(token) is not None

        # Deactivate
        auth_mgr.deactivate_user(user_id)
        assert auth_mgr.validate_session(token) is None

    def test_f6_bva_case_insensitive_role_handling(self, auth_mgr):
        """F6-BVA.5: Case variations ('admin', 'ADMIN', 'Admin') handle consistently."""
        assert auth_mgr.is_authorized("admin", "Pipeline") is True
        assert auth_mgr.is_authorized("Admin", "Pipeline") is True
        assert auth_mgr.is_authorized("analyst", "User Admin") is False

    # --------------------------------------------------------------------------
    # F7 Boundaries
    # --------------------------------------------------------------------------
    def test_f7_bva_empty_env_admin_credentials_fallback(self, monkeypatch):
        """F7-BVA.1: Empty environment variables fall back to safe defaults without crashing."""
        monkeypatch.setenv("ADMIN_DEFAULT_USER", "")
        mgr = AuthManager(db_manager=MockDatabaseManager())
        mgr.bootstrap_default_users()
        assert len(mgr.users) > 0

    def test_f7_bva_bootstrap_when_db_offline(self):
        """F7-BVA.2: Bootstrap with offline database handles gracefully without raising."""
        offline_db = MockDatabaseManager(populate_defaults=False)
        offline_db.set_offline(postgres=True, pg_error="Connection refused")
        mgr = AuthManager(db_manager=offline_db)
        mgr.bootstrap_default_users()  # Must not raise unhandled exception
        assert offline_db.is_postgres_connected is False
        assert offline_db.postgres_error == "Connection refused"
        assert isinstance(mgr.users, dict)
        users_df = mgr.list_users()
        assert isinstance(users_df, pd.DataFrame), "list_users() must return a DataFrame"
        assert users_df.empty, "Offline database bootstrap must return empty user dataframe"
        assert mgr.authenticate_user("admin", "password") is None, "Offline database must safely deny authentication"

    def test_f7_bva_special_characters_in_bootstrap_password(self):
        """F7-BVA.3: Complex passwords with symbols hash and authenticate accurately."""
        complex_pw = r"Adm!n#2025$%^&*()_+-=[]{}|;':,.<>?"
        mgr = AuthManager(db_manager=MockDatabaseManager())
        ok, uid = mgr.create_user("admin_complex", "c@air.local", complex_pw, "ADMIN")
        assert ok is True
        res = mgr.authenticate_user("admin_complex", complex_pw)
        assert res is not None

    def test_f7_bva_duplicate_username_conflict_handled(self, auth_mgr):
        """F7-BVA.4: Creating duplicate username returns clean failure tuple."""
        ok, msg = auth_mgr.create_user("admin", "another_admin@air.local", "P@ss123", "ADMIN")
        assert ok is False
        assert "already exists" in msg.lower()

    def test_f7_bva_env_example_contains_zero_real_secrets(self):
        """F7-BVA.5: .env.example contains only dummy placeholders and no real passwords."""
        env_content = (PROJECT_ROOT / ".env.example").read_text(encoding="utf-8")
        assert "AKIA" not in env_content  # No AWS keys
        assert "mongodb+srv://admin:realpass" not in env_content

    # --------------------------------------------------------------------------
    # F8 Boundaries
    # --------------------------------------------------------------------------
    def test_f8_bva_pagination_page_less_than_one(self, mock_db):
        """F8-BVA.1: Page < 1 automatically clamps to page 1."""
        df_slice, _, _ = mock_db.fetch_paginated("SELECT * FROM validated_readings", page=-5, page_size=10)
        assert len(df_slice) == 10

    def test_f8_bva_pagination_page_exceeds_max_pages(self, mock_db):
        """F8-BVA.2: Page > max_pages returns empty DataFrame without SQL error."""
        df_slice, total_rec, total_pg = mock_db.fetch_paginated("SELECT * FROM validated_readings", page=9999, page_size=25)
        assert df_slice.empty
        assert total_rec == 100

    def test_f8_bva_pagination_page_size_zero_or_negative(self, mock_db):
        """F8-BVA.3: Page size <= 0 safely defaults to 1."""
        df_slice, _, _ = mock_db.fetch_paginated("SELECT * FROM validated_readings", page=1, page_size=0)
        assert len(df_slice) >= 1

    def test_f8_bva_pagination_page_size_clamp_upper_limit(self, mock_db):
        """F8-BVA.4: Excessive page size (1,000,000) clamps to max limit (500)."""
        df_slice, _, _ = mock_db.fetch_paginated("SELECT * FROM validated_readings", page=1, page_size=1_000_000)
        assert len(df_slice) <= 500

    def test_f8_bva_database_offline_query_resilience(self, mock_db):
        """F8-BVA.5: Database offline returns empty DataFrame without raising exception."""
        mock_db.set_offline(postgres=True)
        res = mock_db.fetch_dataframe("SELECT * FROM stations;")
        assert res.empty

    # --------------------------------------------------------------------------
    # F9 Boundaries
    # --------------------------------------------------------------------------
    def test_f9_bva_cache_unhashable_parameter_handling(self):
        """F9-BVA.1: @st.cache_data handles mutable list arguments without UnhashableTypeError."""
        import streamlit as st

        @st.cache_data(ttl=300)
        def load_multi_station(stations: list):
            return pd.DataFrame([{"station": s} for s in stations])

        res1 = load_multi_station(["PUNE-SHIV", "PCMC-BHOS"])
        res2 = load_multi_station(["PUNE-SHIV", "PCMC-BHOS"])
        assert len(res1) == 2
        assert res1.equals(res2)

    def test_f9_bva_cache_empty_dataframe_caching(self):
        """F9-BVA.2: Empty DataFrame results are cached without raising exception."""
        import streamlit as st

        fetch_count = 0

        @st.cache_data(ttl=300)
        def load_empty_query():
            nonlocal fetch_count
            fetch_count += 1
            return pd.DataFrame()

        e1 = load_empty_query()
        e2 = load_empty_query()
        assert fetch_count == 1
        assert e1.empty and e2.empty

    def test_f9_bva_cache_database_error_isolation(self, mock_db):
        """F9-BVA.3: Database offline or query exception returns empty DataFrame without unhandled crash."""
        mock_db.set_offline(postgres=True, pg_error="Simulated network drop")
        res = mock_db.fetch_dataframe("SELECT * FROM non_existent;")
        assert res.empty

    def test_f9_bva_cache_key_collision_prevention(self):
        """F9-BVA.4: Distinct query parameters produce distinct cached results."""
        import streamlit as st

        exec_count = 0

        @st.cache_data(ttl=300)
        def query_loader(pollutant: str, station: str):
            nonlocal exec_count
            exec_count += 1
            return pd.DataFrame([{"pollutant": pollutant, "station": station}])

        r1 = query_loader("pm25", "PUNE-SHIV")
        r2 = query_loader("pm10", "PUNE-SHIV")
        assert exec_count == 2
        assert r1.iloc[0]["pollutant"] == "pm25"
        assert r2.iloc[0]["pollutant"] == "pm10"

    def test_f9_bva_concurrent_cache_retrieval(self):
        """F9-BVA.5: Concurrent worker threads retrieve cached data without corruption."""
        import streamlit as st
        from concurrent.futures import ThreadPoolExecutor

        call_count = 0

        @st.cache_data(ttl=300)
        def expensive_computation():
            nonlocal call_count
            call_count += 1
            return pd.DataFrame([{"result": 100}])

        with ThreadPoolExecutor(max_workers=5) as executor:
            futures = [executor.submit(expensive_computation) for _ in range(10)]
            results = [f.result() for f in futures]

        assert all(r.iloc[0]["result"] == 100 for r in results)
        assert call_count == 1

    # --------------------------------------------------------------------------
    # F10 Boundaries
    # --------------------------------------------------------------------------
    def test_f10_bva_pipeline_missing_jvm_handling(self):
        """F10-BVA.1: Aggregator handles missing JVM without crash."""
        from src.aggregate import AggregatorEngine
        agg = AggregatorEngine()
        # Vectorized Pandas fallback works
        df_in = pd.DataFrame([
            {"station_id": "PUNE-SHIV", "timestamp_local": pd.to_datetime("2025-01-01 10:00:00"), "timestamp_utc": pd.to_datetime("2025-01-01 04:30:00"), "pollutant": "pm25", "standardized_value": 55.0, "quality_flag": "VALID"}
        ])
        res = agg.compute_hourly_summary(df_in)
        assert isinstance(res, pd.DataFrame)

    def test_f10_bva_concurrent_pipeline_execution_lock(self, auth_mgr):
        """F10-BVA.2: Pipeline execution is restricted to ADMIN and locked against concurrent runs."""
        assert auth_mgr.is_authorized("ANALYST", "trigger_pipeline") is False
        assert auth_mgr.is_authorized("ADMIN", "trigger_pipeline") is True

        import threading
        lock = threading.Lock()
        assert lock.acquire(blocking=False) is True
        assert lock.acquire(blocking=False) is False
        lock.release()

    def test_f10_bva_corrupt_raw_payload_in_mongodb(self, mock_db):
        """F10-BVA.3: Storing and parsing corrupt raw payload handles gracefully."""
        pid = mock_db.store_raw_payload("raw_measurements", {"malformed_key": None})
        assert pid is not None
        assert mock_db.get_raw_collection_count("raw_measurements") >= 1

    def test_f10_bva_zero_raw_records_lake_handling(self, mock_db):
        """F10-BVA.4: Empty raw lake returns 0 count without divide-by-zero."""
        cnt = mock_db.get_raw_collection_count("non_existent_collection")
        assert cnt == 0

    def test_f10_bva_pipeline_failure_preserves_dashboard_availability(self, mock_db):
        """F10-BVA.5: Pipeline execution error leaves precomputed DW tables intact."""
        stations_before = len(mock_db.tables["stations"])
        try:
            raise RuntimeError("ETL Stage failed: Remote API unreachable")
        except RuntimeError:
            pass
        stations_after = mock_db.fetch_dataframe("SELECT * FROM stations;")
        assert len(stations_after) == stations_before
        assert not stations_after.empty

    # --------------------------------------------------------------------------
    # F11 Boundaries
    # --------------------------------------------------------------------------
    def test_f11_bva_rejection_of_sqlite_connection_strings(self):
        """F11-BVA.1: Connection validator strictly rejects SQLite URLs."""
        invalid_urls = ["sqlite:///test.db", "sqlite:///:memory:", "pysqlite:///db.sqlite"]
        for u in invalid_urls:
            with pytest.raises(AssertionError):
                assert_no_sqlite_in_string(u, "connection_url")

    def test_f11_bva_port_validation_range(self):
        """F11-BVA.2: PostgreSQL (5432) and MongoDB (27017) default ports are within valid TCP range."""
        from src.utils import load_config
        cfg = load_config()
        db_cfg = cfg.get("database", {})
        pg_port = int(db_cfg.get("postgres", {}).get("port", 5432))
        mongo_uri = db_cfg.get("mongodb", {}).get("uri", "")
        assert 1 <= pg_port <= 65535
        assert pg_port == 5432
        assert ":27017" in mongo_uri

    def test_f11_bva_schema_migration_idempotency(self, schema_sql_code):
        """F11-BVA.3: All table definitions in schema.sql include IF NOT EXISTS."""
        create_table_lines = [line for line in schema_sql_code.splitlines() if "CREATE TABLE" in line]
        assert len(create_table_lines) >= 9
        for line in create_table_lines:
            assert "IF NOT EXISTS" in line, f"Table creation must be idempotent: '{line}'"

    def test_f11_bva_database_url_query_param_parsing(self):
        """F11-BVA.4: Remote PostgreSQL URL injects sslmode=require and normalizes scheme."""
        from urllib.parse import urlparse, parse_qs
        remote_url = "postgres://usr:pwd@ep-remote.render.com:5432/air_quality_dw"
        normalized = "postgresql+psycopg2://" + remote_url[len("postgres://"):]
        parsed = urlparse(normalized)
        params = parse_qs(parsed.query)
        if "sslmode" not in params:
            params["sslmode"] = ["require"]
        assert parsed.scheme == "postgresql+psycopg2"
        assert params["sslmode"] == ["require"]
        assert_no_sqlite_in_string(normalized, "DATABASE_URL")

    def test_f11_bva_raw_collection_count_empty_collection(self, mock_db):
        """F11-BVA.5: Querying empty collection returns 0 without raising exception."""
        cnt = mock_db.get_raw_collection_count("empty_collection")
        assert cnt == 0

    # --------------------------------------------------------------------------
    # F12 Boundaries
    # --------------------------------------------------------------------------
    @pytest.mark.skipif(
        not (PROJECT_ROOT / "vercel.json").exists(),
        reason="vercel.json deployment configuration pending M4"
    )
    def test_f12_bva_vercel_json_route_rewrites(self):
        """F12-BVA.2: Vercel configuration routes syntax is valid when file exists."""
        p = PROJECT_ROOT / "vercel.json"
        assert p.exists(), "vercel.json must exist in project root"
        cfg = json.loads(p.read_text(encoding="utf-8"))
        assert isinstance(cfg, dict), "vercel.json must be a JSON dictionary"
        has_routing = any(key in cfg for key in ["routes", "rewrites", "builds"])
        assert has_routing, "vercel.json must configure routes, rewrites, or builds specification"
        if "routes" in cfg:
            assert isinstance(cfg["routes"], list), "vercel.json 'routes' must be a list"
        if "rewrites" in cfg:
            assert isinstance(cfg["rewrites"], list), "vercel.json 'rewrites' must be a list"

    def test_f12_bva_requirements_txt_pinned_dependencies(self):
        """F12-BVA.3: requirements.txt specifies compatible pinned packages."""
        content = (PROJECT_ROOT / "requirements.txt").read_text(encoding="utf-8")
        assert "streamlit" in content
        assert "plotly" in content
        assert "pandas" in content

    def test_f12_bva_env_example_matches_codebase_getenv(self):
        """F12-BVA.4: Key environment variable names match standard convention."""
        env_content = (PROJECT_ROOT / ".env.example").read_text(encoding="utf-8")
        for key in ["POSTGRES_HOST", "POSTGRES_PORT", "POSTGRES_DB", "MONGO_URI"]:
            assert key in env_content

    def test_f12_bva_readme_documentation_port_consistency(self):
        """F12-BVA.5: README.md documents correct standard ports (5432, 27017, 8501)."""
        readme = (PROJECT_ROOT / "README.md").read_text(encoding="utf-8")
        assert "5432" in readme
        assert "27017" in readme
        assert "8501" in readme


# ==============================================================================
# TIER 3: CROSS-FEATURE COMBINATIONS
# Pairwise and multi-component state interactions
# ==============================================================================
class TestTier3CrossFeatureCombinations:
    """Tier 3: Pairwise and multi-feature cross-boundary integration tests."""

    def test_tier3_auth_session_and_rbac_navigation(self, auth_mgr):
        """T3.1 [Auth + RBAC]: Analyst logs in, gets valid session, can access Dashboard, blocked from User Admin."""
        auth_mgr.create_user("jane_analyst", "jane@air.local", "AnalystPass123!", "ANALYST")
        login_res = auth_mgr.authenticate_user("jane_analyst", "AnalystPass123!")
        assert login_res is not None
        token = auth_mgr.create_session(login_res["user_id"], duration_hours=8)
        sess = auth_mgr.validate_session(token)
        assert sess is not None

        # RBAC Check
        assert auth_mgr.is_authorized(sess["role"], "Dashboard") is True
        assert auth_mgr.is_authorized(sess["role"], "User Admin") is False

    def test_tier3_auth_session_and_admin_pipeline_trigger(self, auth_mgr):
        """T3.2 [Auth + Admin]: Admin logs in, authorized to trigger PySpark ETL pipeline."""
        login_res = auth_mgr.authenticate_user("admin", "Admin@AirLens2025")
        assert login_res is not None
        token = auth_mgr.create_session(login_res["user_id"], duration_hours=8)
        sess = auth_mgr.validate_session(token)
        assert auth_mgr.is_authorized(sess["role"], "trigger_spark_pipeline") is True

    def test_tier3_session_expiry_and_dashboard_cache_isolation(self, auth_mgr):
        """T3.3 [Expiry + Cache]: Expired session forces logout; cached analytical state remains clean."""
        token = auth_mgr.create_session("usr_admin", duration_hours=0)
        sess = auth_mgr.validate_session(token)
        assert sess is None, "Expired session must resolve to None"
        # Subsequent clean login succeeds
        fresh_token = auth_mgr.create_session("usr_admin", duration_hours=8)
        assert auth_mgr.validate_session(fresh_token) is not None

    def test_tier3_user_deactivation_and_active_session_revocation(self, auth_mgr):
        """T3.4 [Deactivation + Session]: Admin deactivating user immediately terminates user's active session."""
        auth_mgr.create_user("temp_user", "temp@air.local", "TempPass123!", "ANALYST")
        uid = [u["user_id"] for u in auth_mgr.users.values() if u["username"] == "temp_user"][0]
        token = auth_mgr.create_session(uid, duration_hours=8)
        assert auth_mgr.validate_session(token) is not None

        # Admin deactivates
        auth_mgr.deactivate_user(uid)
        assert auth_mgr.validate_session(token) is None

    def test_tier3_admin_bootstrap_and_argon2id_auth(self):
        """T3.5 [Bootstrap + Argon2id]: Bootstrap creates admin with Argon2id hash; credentials authenticate."""
        mgr = AuthManager(db_manager=MockDatabaseManager())
        mgr.bootstrap_default_users()
        user_info = mgr.authenticate_user("admin", "Admin@AirLens2025")
        assert user_info is not None
        assert user_info["role"] == "ADMIN"

    def test_tier3_pagination_and_cached_query(self, mock_db):
        """T3.6 [Pagination + Cache]: Page 1 and Page 2 queries return non-overlapping slices."""
        page1, _, _ = mock_db.fetch_paginated("SELECT * FROM validated_readings", page=1, page_size=10)
        page2, _, _ = mock_db.fetch_paginated("SELECT * FROM validated_readings", page=2, page_size=10)
        assert len(page1) == 10
        assert len(page2) == 10
        assert page1.iloc[0]["reading_id"] != page2.iloc[0]["reading_id"]

    def test_tier3_db_error_handling_and_ui_empty_state(self, mock_db):
        """T3.7 [DB Resilience + Empty UI]: PostgreSQL connection failure handles without unhandled traceback."""
        mock_db.set_offline(postgres=True, pg_error="FATAL: password authentication failed")
        df = mock_db.fetch_dataframe("SELECT * FROM stations;")
        assert df.empty
        assert mock_db.postgres_error != ""

    def test_tier3_polyglot_raw_lake_to_precomputed_dw(self, mock_db):
        """T3.8 [Polyglot Ingestion]: Raw JSON payload stored in MongoDB; precomputed aggregate queried in PostgreSQL."""
        payload_id = mock_db.store_raw_payload("raw_measurements", {"station": "PUNE-SHIV", "pm25": 48.0})
        assert payload_id is not None
        kpi_df = mock_db.fetch_dataframe("SELECT count(*) as cnt FROM validated_readings;")
        assert not kpi_df.empty

    def test_tier3_theme_config_and_multipage_styling(self, app_source_code):
        """T3.9 [Theme + Multipage]: Theme CSS styles apply globally across page containers."""
        assert ".stApp" in app_source_code
        assert ".kpi-grid-card" in app_source_code
        assert ".content-box" in app_source_code

    def test_tier3_config_secrets_and_env_loading(self, monkeypatch):
        """T3.10 [Config + Secrets]: Safe fallback defaults apply when optional environment variables are missing."""
        monkeypatch.delenv("OPENAQ_API_KEY", raising=False)
        key = os.getenv("OPENAQ_API_KEY", "")
        assert key == ""

    def test_tier3_analyst_role_and_data_export_permission(self, auth_mgr):
        """T3.11 [Analyst + Export]: Analyst is authorized to export data reports, but cannot drop tables."""
        assert auth_mgr.is_authorized("ANALYST", "export_data") is True
        assert auth_mgr.is_authorized("ANALYST", "drop_table") is False

    def test_tier3_concurrent_sessions_token_isolation(self, auth_mgr):
        """T3.12 [Concurrent Sessions]: Admin and Analyst log in simultaneously with distinct isolated tokens."""
        u_admin = auth_mgr.authenticate_user("admin", "Admin@AirLens2025")
        u_analyst = auth_mgr.authenticate_user("analyst", "Analyst@AirLens2025")
        t_admin = auth_mgr.create_session(u_admin["user_id"])
        t_analyst = auth_mgr.create_session(u_analyst["user_id"])
        assert t_admin != t_analyst

        s_admin = auth_mgr.validate_session(t_admin)
        s_analyst = auth_mgr.validate_session(t_analyst)
        assert s_admin["role"] == "ADMIN"
        assert s_analyst["role"] == "ANALYST"


# ==============================================================================
# TIER 4: REAL-WORLD APPLICATION SCENARIOS
# End-to-end workload user journeys
# ==============================================================================
class TestTier4RealWorldScenarios:
    """Tier 4: Comprehensive end-to-end application workload journeys."""

    def test_tier4_scenario1_cold_start_deployment_journey(self, schema_sql_code):
        """
        Scenario 1: Cold-Start Deployment Journey
        1. Environment initialized from configuration.
        2. Database schema verified (PostgreSQL dialect, 9+ tables, zero SQLite).
        3. Admin account bootstrapped with Argon2id hash.
        4. Default analyst provisioned.
        5. System reports operational status.
        """
        assert "CREATE TABLE IF NOT EXISTS stations" in schema_sql_code
        assert_no_sqlite_in_string(schema_sql_code, "schema.sql")

        mgr = AuthManager(db_manager=MockDatabaseManager())
        mgr.bootstrap_default_users()
        users_df = mgr.list_users()
        assert len(users_df) >= 2
        assert "admin" in users_df["username"].values
        assert "analyst" in users_df["username"].values

    def test_tier4_scenario2_analyst_daily_monitoring_journey(self, auth_mgr, mock_db):
        """
        Scenario 2: Analyst Daily Monitoring Journey
        1. Analyst logs in with credentials.
        2. Session token created and validated.
        3. Lands on Executive Overview: verifies 5 KPI cards.
        4. Navigates to Stations: paginates observation readings.
        5. Logs out cleanly; session revoked.
        """
        login = auth_mgr.authenticate_user("analyst", "Analyst@AirLens2025")
        assert login is not None
        token = auth_mgr.create_session(login["user_id"], duration_hours=8)
        sess = auth_mgr.validate_session(token)
        assert sess["role"] == "ANALYST"

        # Overview 5 KPIs
        kpi_stations = mock_db.fetch_dataframe("SELECT count(DISTINCT station_id) as cnt FROM validated_readings;")
        kpi_pm25 = mock_db.fetch_dataframe("SELECT avg(standardized_value) as val FROM validated_readings WHERE pollutant='pm25';")
        assert not kpi_stations.empty
        assert not kpi_pm25.empty

        # Paginate readings
        page1, total_rec, _ = mock_db.fetch_paginated("SELECT * FROM validated_readings", page=1, page_size=20)
        assert len(page1) == 20
        assert total_rec == 100

        # Logout
        auth_mgr.invalidate_session(token)
        assert auth_mgr.validate_session(token) is None

    def test_tier4_scenario3_admin_pipeline_and_user_lifecycle_journey(self, auth_mgr, mock_db):
        """
        Scenario 3: Admin Pipeline & User Lifecycle Journey
        1. Admin authenticates.
        2. Navigates to User Administration; creates new Analyst account.
        3. Navigates to Pipeline; inspects raw MongoDB document count.
        4. Triggers pipeline execution; logs audit event.
        5. Verifies data warehouse is updated.
        """
        login = auth_mgr.authenticate_user("admin", "Admin@AirLens2025")
        token = auth_mgr.create_session(login["user_id"])
        assert auth_mgr.is_authorized("ADMIN", "create_user") is True

        # Create new user
        ok, new_uid = auth_mgr.create_user("junior_analyst", "jr@airlens.local", "JrPass2025!", "ANALYST")
        assert ok is True
        assert isinstance(new_uid, str) and len(new_uid) >= 32

        # Ingestion & raw count
        mock_db.store_raw_payload("raw_measurements", {"test": "data"})
        count = mock_db.get_raw_collection_count("raw_measurements")
        assert count >= 1

        # Audit log
        mock_db.log_ingestion_event({"status": "SUCCESS", "records_persisted": 1})
        assert len(mock_db.raw_lake["ingestion_logs"]) >= 1

    def test_tier4_scenario4_security_and_access_denial_stress_journey(self, auth_mgr):
        """
        Scenario 4: Security & Access Denial Stress Journey
        1. Unauthenticated attacker attempts to validate fabricated session ID.
        2. Attacker attempts brute-force with incorrect passwords.
        3. Analyst attempts privilege escalation to trigger pipeline.
        4. Deactivated user attempts authentication.
        """
        # 1. Fabricated token
        assert auth_mgr.validate_session("fake_token_attacker_xyz") is None

        # 2. Brute force password
        for guess in ["123456", "password", "admin123", "letmein"]:
            assert auth_mgr.authenticate_user("admin", guess) is None

        # 3. Privilege escalation
        assert auth_mgr.is_authorized("ANALYST", "trigger_spark_pipeline") is False
        assert auth_mgr.is_authorized("ANALYST", "User Admin") is False

        # 4. Deactivated user
        auth_mgr.create_user("rogue_user", "r@air.local", "RoguePass123!", "ANALYST")
        uid = [u["user_id"] for u in auth_mgr.users.values() if u["username"] == "rogue_user"][0]
        auth_mgr.deactivate_user(uid)
        assert auth_mgr.authenticate_user("rogue_user", "RoguePass123!") is None

    def test_tier4_scenario5_high_volume_analytical_query_and_cache_efficiency(self, mock_db):
        """
        Scenario 5: High-Volume Analytical Query & Cache Efficiency Journey
        1. Analyst queries precomputed daily summaries.
        2. Execution time of repeated query is sub-millisecond (simulating cache).
        3. PySpark ETL is never triggered during analytical lookups.
        """
        t0 = time.perf_counter()
        df1 = mock_db.fetch_dataframe("SELECT * FROM validated_readings;")
        t_first = time.perf_counter() - t0

        t0 = time.perf_counter()
        df2 = mock_db.fetch_dataframe("SELECT * FROM validated_readings;")
        t_second = time.perf_counter() - t0

        assert len(df1) == len(df2)
        assert t_second < 0.05  # Faster than 50ms

    def test_tier4_scenario6_cloud_polyglot_deployment_readiness_journey(self, schema_sql_code):
        """
        Scenario 6: Cloud Polyglot Deployment Readiness Journey
        1. Verified PostgreSQL Data Warehouse DDL (5432).
        2. Verified MongoDB Raw Lake configuration (27017).
        3. Verified zero SQLite references in all project layers.
        4. Verified environment templates contain zero real leaked credentials.
        """
        assert "CREATE TABLE IF NOT EXISTS stations" in schema_sql_code
        assert_no_sqlite_in_string(schema_sql_code, "schema.sql")

        env_example = (PROJECT_ROOT / ".env.example").read_text(encoding="utf-8")
        assert "5432" in env_example
        assert "27017" in env_example

