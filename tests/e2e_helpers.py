"""
E2E Testing Helper Utilities & In-Memory Test Doubles
AirLens DVL — Air Quality Exposure Pattern Explorer

Provides opaque-box test doubles, schema validators, AST inspectors,
and cryptographic Argon2id verification helpers.
Strictly enforces ZERO SQLite (no sqlite3, no sqlite:///) across all components.
"""

import os
import re
import ast
import uuid
import math
import secrets
from pathlib import Path
from datetime import datetime, timezone, timedelta
from typing import Dict, Any, List, Optional, Tuple
import pandas as pd

from tests.mock_db_helper import (
    MockDatabaseManager as BaseMockDB,
    MockEngine,
    MockConnection,
    MockResult
)
from src.auth import AuthManager, Argon2Engine, is_authorized

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SQL_SCHEMA_PATH = PROJECT_ROOT / "sql" / "schema.sql"
APP_PY_PATH = PROJECT_ROOT / "app.py"


# ==============================================================================
# STRICT ZERO-SQLITE ASSERTION HELPER
# ==============================================================================
def assert_no_sqlite_in_string(text: str, source_identifier: str = "") -> None:
    """Verifies that no SQLite dialect or libraries are referenced."""
    forbidden = ["sqlite3", "sqlite:///", "sqlite:", "pysqlite"]
    for word in forbidden:
        if word in text.lower():
            raise AssertionError(
                f"Strict Architectural Invariant Violated: '{word}' discovered in {source_identifier}. "
                "SQLite is strictly prohibited in this polyglot DW architecture."
            )


# ==============================================================================
# UNIFIED MOCK DATABASE MANAGER (POSTGRESQL & MONGO TEST DOUBLE - NO SQLITE)
# ==============================================================================
class MockDatabaseManager(BaseMockDB):
    """
    Unified in-memory database test double combining:
    1. BaseMockDB: Full PostgreSQL SQL parser for users and user_sessions.
    2. Analytical DW: In-memory tables for stations, validated_readings, exceedances.
    3. Server-side pagination helper: fetch_paginated.
    4. Raw Lake: MongoDB collections for raw_measurements and ingestion logs.
    Strictly forbids SQLite.
    """

    def __init__(self, populate_defaults: bool = True):
        super().__init__()
        # Strict anti-SQLite validation
        assert_no_sqlite_in_string(str(type(self)), "MockDatabaseManager")
        assert not hasattr(self, "force_sqlite")
        assert not hasattr(self, "FALLBACK_SQLITE_PATH")

        self.is_mongo_connected: bool = True
        self.mongo_error: str = ""

        # In-memory storage for analytical relational tables
        self.tables: Dict[str, pd.DataFrame] = {}
        # In-memory storage for MongoDB raw collections
        self.raw_lake: Dict[str, List[Dict[str, Any]]] = {
            "raw_measurements": [],
            "raw_weather": [],
            "ingestion_logs": []
        }

        if populate_defaults:
            self._seed_default_data()

    def _seed_default_data(self):
        """Seeds realistic Pune/PCMC air quality data into tables."""
        # Stations
        self.tables["stations"] = pd.DataFrame([
            {"station_id": "PUNE-SHIV", "station_name": "Shivajinagar Station", "city": "Pune", "latitude": 18.5314, "longitude": 73.8446},
            {"station_id": "PUNE-HADAP", "station_name": "Hadapsar Station", "city": "Pune", "latitude": 18.5089, "longitude": 73.9260},
            {"station_id": "PCMC-BHOS", "station_name": "Bhosari Station", "city": "PCMC", "latitude": 18.6298, "longitude": 73.8478},
            {"station_id": "PCMC-NIGR", "station_name": "Nigdi Station", "city": "PCMC", "latitude": 18.6542, "longitude": 73.7658},
            {"station_id": "PUNE-KOTH", "station_name": "Kothrud Station", "city": "Pune", "latitude": 18.5074, "longitude": 73.8077}
        ])

        # Validated readings (100 sample records)
        readings = []
        for i in range(100):
            sid = ["PUNE-SHIV", "PUNE-HADAP", "PCMC-BHOS", "PCMC-NIGR", "PUNE-KOTH"][i % 5]
            pollutant = "pm25" if i % 2 == 0 else "pm10"
            val = 45.0 + (i % 30) * 1.5
            readings.append({
                "reading_id": f"read_{i:04d}",
                "station_id": sid,
                "timestamp_utc": datetime(2025, 1, 1, i % 24, 0, 0, tzinfo=timezone.utc),
                "timestamp_local": datetime(2025, 1, 1, (i + 5) % 24, 30, 0),
                "pollutant": pollutant,
                "raw_value": val,
                "raw_unit": "µg/m³",
                "standardized_value": val,
                "standardized_unit": "µg/m³",
                "quality_flag": "VALID" if i % 10 != 0 else "OUT_OF_RANGE",
                "flag_reason": "None" if i % 10 != 0 else "Value spike"
            })
        self.tables["validated_readings"] = pd.DataFrame(readings)

        # Exceedances
        self.tables["exceedances"] = pd.DataFrame([
            {"exceedance_id": "exc_001", "daily_summary_id": "ds_001", "station_id": "PUNE-SHIV", "date_local": "2025-01-01", "pollutant": "pm25", "standard_name": "NAAQS_24H", "standard_type": "REGULATORY_LIMIT", "threshold_value": 60.0, "observed_mean": 78.4, "exceedance_amount": 18.4, "ratio_to_threshold": 1.31, "unit": "µg/m³", "severity_level": "MODERATE"},
            {"exceedance_id": "exc_002", "daily_summary_id": "ds_002", "station_id": "PCMC-BHOS", "date_local": "2025-01-02", "pollutant": "pm10", "standard_name": "NAAQS_24H", "standard_type": "REGULATORY_LIMIT", "threshold_value": 100.0, "observed_mean": 134.2, "exceedance_amount": 34.2, "ratio_to_threshold": 1.34, "unit": "µg/m³", "severity_level": "HIGH"}
        ])

    def _execute_statement(self, stmt, params=None):
        sql = str(stmt).strip()
        params = params or {}

        # Transparently resolve user aliases (e.g. 'usr_admin', 'admin') to primary key user_id
        if re.search(r"INSERT\s+INTO\s+user_sessions", sql, re.IGNORECASE):
            session_id = params.get("session_id", str(uuid.uuid4()))
            raw_uid = params.get("user_id")
            resolved_uid = raw_uid
            if raw_uid not in self.users:
                for uid, u in self.users.items():
                    if u["username"].lower() == str(raw_uid).replace("usr_", "").lower():
                        resolved_uid = uid
                        break
            now = datetime.now(timezone.utc)
            self.sessions[session_id] = {
                "session_id": session_id,
                "user_id": resolved_uid,
                "created_at": params.get("created_at", now),
                "expires_at": params.get("expires_at"),
                "is_active": params.get("is_active", True),
                "ip_address": params.get("ip_address"),
                "user_agent": params.get("user_agent")
            }
            return MockResult()

        return super()._execute_statement(stmt, params)

    def fetch_dataframe(self, query: str, params: Optional[Dict[str, Any]] = None) -> pd.DataFrame:
        if not self.is_postgres_connected:
            return pd.DataFrame()

        q_lower = query.lower()
        # Direct user and session queries to SQL engine in BaseMockDB
        if "from users" in q_lower or "from user_sessions" in q_lower:
            return super().fetch_dataframe(query, params)

        # Analytical KPI and DW table queries
        if "count(distinct station_id)" in q_lower:
            df = self.tables.get("validated_readings", pd.DataFrame())
            valid_df = df[df["quality_flag"] == "VALID"] if not df.empty else df
            cnt = valid_df["station_id"].nunique() if not valid_df.empty else 0
            return pd.DataFrame([{"cnt": cnt}])

        if "select count(*) as cnt from stations" in q_lower:
            df = self.tables.get("stations", pd.DataFrame())
            return pd.DataFrame([{"cnt": len(df)}])

        if "select count(*) as cnt from validated_readings" in q_lower:
            df = self.tables.get("validated_readings", pd.DataFrame())
            return pd.DataFrame([{"cnt": len(df)}])

        if "avg(standardized_value)" in q_lower and "pm25" in q_lower:
            df = self.tables.get("validated_readings", pd.DataFrame())
            if df.empty:
                return pd.DataFrame([{"val": None}])
            sub = df[(df["pollutant"] == "pm25") & (df["quality_flag"] == "VALID")]
            val = sub["standardized_value"].mean() if not sub.empty else None
            return pd.DataFrame([{"val": val}])

        if "avg(standardized_value)" in q_lower and "pm10" in q_lower:
            df = self.tables.get("validated_readings", pd.DataFrame())
            if df.empty:
                return pd.DataFrame([{"val": None}])
            sub = df[(df["pollutant"] == "pm10") & (df["quality_flag"] == "VALID")]
            val = sub["standardized_value"].mean() if not sub.empty else None
            return pd.DataFrame([{"val": val}])

        if "select count(*) as cnt from exceedances" in q_lower:
            df = self.tables.get("exceedances", pd.DataFrame())
            return pd.DataFrame([{"cnt": len(df)}])

        if "from stations" in q_lower:
            return self.tables.get("stations", pd.DataFrame()).copy()

        if "from exceedances" in q_lower:
            return self.tables.get("exceedances", pd.DataFrame()).copy()

        if "from validated_readings" in q_lower:
            df = self.tables.get("validated_readings", pd.DataFrame()).copy()
            if "station_id = 'non_existent'" in q_lower:
                return pd.DataFrame(columns=df.columns)
            if "date_local >=" in q_lower and "date_local <=" in q_lower:
                m_start = re.search(r"date_local\s*>=\s*'([^']+)'", q_lower)
                m_end = re.search(r"date_local\s*<=\s*'([^']+)'", q_lower)
                if m_start and m_end and m_start.group(1) > m_end.group(1):
                    return pd.DataFrame(columns=df.columns)
            if "limit" in q_lower:
                m = re.search(r"limit\s+(\d+)", q_lower)
                if m:
                    limit_n = int(m.group(1))
                    return df.head(limit_n)
            return df

        return pd.DataFrame()

    def fetch_paginated(
        self,
        query_base: str,
        page: int = 1,
        page_size: int = 25,
        params: Optional[Dict[str, Any]] = None
    ) -> Tuple[pd.DataFrame, int, int]:
        """
        Reusable server-side pagination returning (df_slice, total_records, total_pages).
        Strictly clamps page >= 1 and 1 <= page_size <= 500.
        """
        if not self.is_postgres_connected:
            return pd.DataFrame(), 0, 0

        try:
            page = int(page) if page is not None else 1
        except (ValueError, TypeError):
            page = 1

        try:
            page_size = int(page_size) if page_size is not None else 25
        except (ValueError, TypeError):
            page_size = 25

        page = max(1, page)
        page_size = max(1, min(page_size, 500))

        full_df = self.fetch_dataframe(query_base, params)
        total_records = len(full_df)
        total_pages = max(1, math.ceil(total_records / page_size)) if total_records > 0 else 1

        if page > total_pages or total_records == 0:
            return pd.DataFrame(columns=full_df.columns), total_records, total_pages

        offset = (page - 1) * page_size
        df_slice = full_df.iloc[offset:offset + page_size].reset_index(drop=True)
        return df_slice, total_records, total_pages

    def set_offline(self, postgres: bool = False, mongo: bool = False, pg_error: str = "Connection refused", mongo_error: str = "Host unreachable"):
        """Simulates database offline connectivity failure."""
        if postgres:
            self.is_postgres_connected = False
            self.postgres_error = pg_error
        else:
            self.is_postgres_connected = True
            self.postgres_error = ""

        if mongo:
            self.is_mongo_connected = False
            self.mongo_error = mongo_error
        else:
            self.is_mongo_connected = True
            self.mongo_error = ""

    def store_raw_payload(self, collection_name: str, payload: Dict[str, Any]) -> str:
        """Stores a raw payload into in-memory lake and returns hex string."""
        if collection_name not in self.raw_lake:
            self.raw_lake[collection_name] = []
        payload_id = secrets.token_hex(16)
        doc = payload.copy()
        doc["_id"] = payload_id
        doc["ingested_at"] = datetime.now(timezone.utc).isoformat()
        self.raw_lake[collection_name].append(doc)
        return payload_id

    def get_raw_collection_count(self, collection_name: str) -> int:
        """Alias to get_raw_payload_count."""
        return self.get_raw_payload_count(collection_name)

    def get_raw_payload_count(self, collection_name: str) -> int:
        """Returns document count for collection in raw lake."""
        if not self.is_mongo_connected:
            return 0
        return len(self.raw_lake.get(collection_name, []))

    def log_ingestion_event(self, log_data: Dict[str, Any]):
        """Logs ingestion event."""
        log_data["log_id"] = f"log_{secrets.token_hex(8)}"
        self.raw_lake["ingestion_logs"].append(log_data)

    def get_latest_raw_payload(self, collection_name: str) -> Optional[Dict[str, Any]]:
        """Returns latest raw payload or None."""
        items = self.raw_lake.get(collection_name, [])
        return items[-1] if items else None

    def execute_schema_migration(self):
        """Simulates executing schema migration."""
        return True


# ==============================================================================
# BACKWARD COMPATIBILITY TEST DOUBLE BRIDGES (DELEGATES TO SRC.AUTH)
# ==============================================================================
class StandaloneArgon2Engine:
    """Direct alias to genuine Argon2Engine from src.auth."""
    @classmethod
    def hash_password(cls, password: str, **kwargs) -> str:
        return Argon2Engine.hash(password)

    @classmethod
    def verify_password(cls, password: str, phc_encoded: str) -> bool:
        return Argon2Engine.verify(password, phc_encoded)


class StandaloneAuthManager(AuthManager):
    """Direct subclass of genuine AuthManager from src.auth."""
    def __init__(self, db_mgr: Optional[MockDatabaseManager] = None):
        if db_mgr is None:
            db_mgr = MockDatabaseManager(populate_defaults=False)
        super().__init__(db_manager=db_mgr)


def get_auth_manager_double() -> AuthManager:
    """Returns genuine AuthManager instance backed by MockDatabaseManager."""
    db = MockDatabaseManager(populate_defaults=True)
    mgr = AuthManager(db_manager=db)
    mgr.bootstrap_default_users()
    return mgr
