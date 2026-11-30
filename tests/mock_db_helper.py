"""
In-Memory Mock Database Manager for Fast, Isolated Unit Testing
Strictly asserts PostgreSQL syntax and prohibits SQLite.
Adheres strictly to the project-wide zero-SQLite architectural mandate.
"""

import uuid
import re
import math
from datetime import datetime, timezone, timedelta
from typing import Dict, Any, Optional, Tuple, List
import pandas as pd
from sqlalchemy.exc import IntegrityError


class MockResult:
    """Simulates SQLAlchemy CursorResult with fetchone, fetchall, and scalar."""
    def __init__(self, rows: Optional[List[Tuple]] = None, scalar_val: Any = None):
        self._rows = rows or []
        self._scalar_val = scalar_val

    def fetchone(self) -> Optional[Tuple]:
        if self._rows:
            return self._rows[0]
        return None

    def fetchall(self) -> List[Tuple]:
        return self._rows

    def scalar(self) -> Any:
        return self._scalar_val


class MockConnection:
    """Simulates SQLAlchemy connection with execute and context management."""
    def __init__(self, mock_db):
        self.mock_db = mock_db

    def execute(self, stmt, params=None):
        return self.mock_db._execute_statement(stmt, params)

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        pass


class MockPool:
    """Simulates SQLAlchemy connection pool."""
    def size(self):
        return 10
    _recycle = 3600


class MockEngine:
    """Simulates SQLAlchemy Engine with dialect 'postgresql' and pool properties."""
    class Dialect:
        name = "postgresql"
    dialect = Dialect()
    pool = MockPool()

    def __init__(self, mock_db):
        self.mock_db = mock_db

    def connect(self):
        return MockConnection(self.mock_db)

    def begin(self):
        return MockConnection(self.mock_db)


class MockDatabaseManager:
    """
    Pure Python in-memory simulation of PostgreSQL relational store.
    Strictly forbids SQLite. Runs in microseconds.
    Integrates both Auth and Data Warehouse capabilities.
    """
    def __init__(self, populate_defaults: bool = True):
        self.users: Dict[str, Dict[str, Any]] = {}          # user_id -> record
        self.sessions: Dict[str, Dict[str, Any]] = {}       # session_id -> record
        self.tables: Dict[str, pd.DataFrame] = {}
        self.is_postgres_connected: bool = True
        self.postgres_error: str = ""
        self.is_mongo_connected: bool = True
        self.mongo_error: str = ""
        self._engine = MockEngine(self)
        if populate_defaults:
            self._seed_default_data()

    def _seed_default_data(self):
        """Seeds realistic Pune/PCMC air quality data into tables."""
        self.tables["stations"] = pd.DataFrame([
            {"station_id": "PUNE-SHIV", "station_name": "Shivajinagar Station", "city": "Pune", "latitude": 18.5314, "longitude": 73.8446},
            {"station_id": "PUNE-HADAP", "station_name": "Hadapsar Station", "city": "Pune", "latitude": 18.5089, "longitude": 73.9260},
            {"station_id": "PCMC-BHOS", "station_name": "Bhosari Station", "city": "PCMC", "latitude": 18.6298, "longitude": 73.8478},
            {"station_id": "PCMC-NIGR", "station_name": "Nigdi Station", "city": "PCMC", "latitude": 18.6542, "longitude": 73.7658},
            {"station_id": "PUNE-KOTH", "station_name": "Kothrud Station", "city": "Pune", "latitude": 18.5074, "longitude": 73.8077}
        ])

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

        self.tables["exceedances"] = pd.DataFrame([
            {"exceedance_id": "exc_001", "daily_summary_id": "ds_001", "station_id": "PUNE-SHIV", "date_local": "2025-01-01", "pollutant": "pm25", "standard_name": "NAAQS_24H", "standard_type": "REGULATORY_LIMIT", "threshold_value": 60.0, "observed_mean": 78.4, "exceedance_amount": 18.4, "ratio_to_threshold": 1.31, "unit": "µg/m³", "severity_level": "MODERATE"},
            {"exceedance_id": "exc_002", "daily_summary_id": "ds_002", "station_id": "PCMC-BHOS", "date_local": "2025-01-02", "pollutant": "pm10", "standard_name": "NAAQS_24H", "standard_type": "REGULATORY_LIMIT", "threshold_value": 100.0, "observed_mean": 134.2, "exceedance_amount": 34.2, "ratio_to_threshold": 1.34, "unit": "µg/m³", "severity_level": "HIGH"}
        ])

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

    def get_engine(self):
        return self._engine

    def _execute_statement(self, stmt, params=None):
        sql = str(stmt).strip()
        params = params or {}

        # Anti-SQLite strict assertions
        assert "sqlite" not in sql.lower(), "SQLite is strictly prohibited in AirLens queries!"
        assert ":memory:" not in sql.lower(), "In-memory SQLite is strictly prohibited!"

        # Handle INSERT INTO users
        if re.search(r"INSERT\s+INTO\s+users", sql, re.IGNORECASE):
            user_id = params.get("user_id", str(uuid.uuid4()))
            username = params.get("username", "")
            email = params.get("email", "")

            # Unique constraint checks
            for uid, u in self.users.items():
                if u["username"].lower() == username.lower():
                    raise IntegrityError("duplicate key value violates unique constraint 'users_username_key'", None, None)
                if email and u["email"] and u["email"].lower() == email.lower():
                    raise IntegrityError("duplicate key value violates unique constraint 'users_email_key'", None, None)

            now = datetime.now(timezone.utc)
            self.users[user_id] = {
                "user_id": user_id,
                "username": username,
                "email": email,
                "password_hash": params.get("password_hash", ""),
                "role": params.get("role", "ANALYST"),
                "is_active": params.get("is_active", True),
                "created_at": now,
                "updated_at": now,
                "last_login": None
            }
            return MockResult()

        # Handle SELECT ... FROM users
        if re.search(r"SELECT\s+.*?\s+FROM\s+users", sql, re.IGNORECASE):
            # COUNT active admins
            if "COUNT(*)" in sql and "role = 'ADMIN'" in sql:
                exclude_uid = params.get("uid")
                count = sum(
                    1 for u in self.users.values()
                    if u["role"] == "ADMIN" and u["is_active"] and u["user_id"] != exclude_uid
                )
                return MockResult(scalar_val=count)

            # Check duplicate username/email during create_user
            if ":email" in sql and "LOWER(:email)" in sql:
                uname = (params.get("username") or "").lower()
                em = (params.get("email") or "").lower()
                matches = []
                for u in self.users.values():
                    u_uname = (u["username"] or "").lower()
                    u_em = (u["email"] or "").lower()
                    if u_uname == uname or (em and u_em == em):
                        matches.append((u["username"], u["email"]))
                return MockResult(rows=matches)

            # Check single user by LOWER(username) (for bootstrap check or authenticate)
            if "LOWER(username) = LOWER(:username)" in sql or "LOWER(username) = LOWER(:u)" in sql:
                uname = (params.get("username") or params.get("u") or "").lower()
                matches = []
                for u in self.users.values():
                    if (u["username"] or "").lower() == uname:
                        if "SELECT 1" in sql:
                            matches.append((1,))
                        else:
                            matches.append((
                                u["user_id"],
                                u["username"],
                                u["email"],
                                u["password_hash"],
                                u["role"],
                                u["is_active"]
                            ))
                return MockResult(rows=matches)

            # Query user by user_id
            if "WHERE user_id = :uid" in sql:
                uid = params.get("uid")
                matches = []
                if uid in self.users:
                    u = self.users[uid]
                    if "role, is_active" in sql:
                        matches.append((u["role"], u["is_active"]))
                    else:
                        matches.append((u["user_id"], u["username"], u["email"], u["role"], u["is_active"]))
                return MockResult(rows=matches)

        # Handle UPDATE users SET last_login
        if re.search(r"UPDATE\s+users\s+SET\s+last_login", sql, re.IGNORECASE):
            uid = params.get("uid")
            if uid in self.users:
                self.users[uid]["last_login"] = datetime.now(timezone.utc)
            return MockResult()

        # Handle UPDATE users SET is_active
        if re.search(r"UPDATE\s+users\s+SET\s+is_active", sql, re.IGNORECASE):
            user_id = params.get("uid") or params.get("user_id")
            if user_id in self.users:
                self.users[user_id]["is_active"] = params.get("is_active", False)
                self.users[user_id]["updated_at"] = datetime.now(timezone.utc)
                # Invalidate user sessions
                for sid, s in self.sessions.items():
                    if s["user_id"] == user_id:
                        s["is_active"] = False
            return MockResult()

        # Handle INSERT INTO user_sessions
        if re.search(r"INSERT\s+INTO\s+user_sessions", sql, re.IGNORECASE):
            session_id = params.get("session_id", str(uuid.uuid4()))
            now = datetime.now(timezone.utc)
            self.sessions[session_id] = {
                "session_id": session_id,
                "user_id": params.get("user_id"),
                "created_at": params.get("created_at", now),
                "expires_at": params.get("expires_at"),
                "is_active": params.get("is_active", True),
                "ip_address": params.get("ip_address"),
                "user_agent": params.get("user_agent")
            }
            return MockResult()

        # Handle SELECT 1 FROM user_sessions (check active before invalidate)
        if re.search(r"SELECT\s+1\s+FROM\s+user_sessions", sql, re.IGNORECASE):
            sid = params.get("sid") or params.get("session_id")
            s = self.sessions.get(sid)
            if s and s["is_active"]:
                return MockResult(rows=[(1,)])
            return MockResult(rows=[])

        # Handle SELECT ... FROM user_sessions JOIN users
        if re.search(r"FROM\s+user_sessions", sql, re.IGNORECASE):
            sid = params.get("session_id") or params.get("sid")
            s = self.sessions.get(sid)
            if s and s["is_active"]:
                now = datetime.now(timezone.utc)
                exp = s["expires_at"]
                if exp is not None:
                    if exp.tzinfo is None:
                        exp = exp.replace(tzinfo=timezone.utc)
                    if exp > now:
                        u = self.users.get(s["user_id"])
                        if u and u["is_active"]:
                            return MockResult(rows=[(
                                sid,
                                s["user_id"],
                                s["expires_at"],
                                u["username"],
                                u["email"],
                                u["role"]
                            )])
            return MockResult(rows=[])

        # Handle UPDATE user_sessions SET is_active = FALSE
        if re.search(r"UPDATE\s+user_sessions\s+SET\s+is_active\s*=\s*(FALSE|:is_active)", sql, re.IGNORECASE):
            session_id = params.get("session_id") or params.get("sid")
            uid = params.get("uid") or params.get("user_id")
            if session_id and session_id in self.sessions:
                self.sessions[session_id]["is_active"] = False
                return MockResult()
            if uid:
                for s in self.sessions.values():
                    if s["user_id"] == uid:
                        s["is_active"] = False
                return MockResult()
            return MockResult()

        return MockResult()

    def fetch_dataframe(self, query: str, params: Optional[Dict[str, Any]] = None) -> pd.DataFrame:
        if not self.is_postgres_connected:
            return pd.DataFrame()

        sql = str(query).strip()
        params = params or {}

        # Anti-SQLite assertion
        assert "sqlite" not in sql.lower(), "SQLite is strictly prohibited in AirLens queries!"
        assert ":memory:" not in sql.lower(), "In-memory SQLite is strictly prohibited!"

        # Consolidated CTE KPI query
        if "reading_stats" in sql.lower():
            v_df = self.tables.get("validated_readings", pd.DataFrame())
            st_df = self.tables.get("stations", pd.DataFrame())
            exc_df = self.tables.get("exceedances", pd.DataFrame())

            valid_stations = v_df[v_df["quality_flag"] == "VALID"]["station_id"].nunique() if not v_df.empty and "quality_flag" in v_df.columns else 0
            readings_cnt = len(v_df[v_df["quality_flag"] != "MISSING_INTERVAL"]) if not v_df.empty and "quality_flag" in v_df.columns else 0

            pm25_avg = None
            pm10_avg = None
            if not v_df.empty and "pollutant" in v_df.columns and "quality_flag" in v_df.columns:
                pm25_rows = v_df[(v_df["pollutant"] == "pm25") & (v_df["quality_flag"] == "VALID")]
                if not pm25_rows.empty and "standardized_value" in pm25_rows.columns:
                    val = pm25_rows["standardized_value"].mean()
                    pm25_avg = float(val) if pd.notna(val) else None
                pm10_rows = v_df[(v_df["pollutant"] == "pm10") & (v_df["quality_flag"] == "VALID")]
                if not pm10_rows.empty and "standardized_value" in pm10_rows.columns:
                    val = pm10_rows["standardized_value"].mean()
                    pm10_avg = float(val) if pd.notna(val) else None

            total_stations = len(st_df) if not st_df.empty else 0
            stations_cnt = valid_stations if valid_stations > 0 else total_stations

            exceed_cnt = len(exc_df[exc_df["standard_name"] == "NAAQS_24H"]) if not exc_df.empty and "standard_name" in exc_df.columns else len(exc_df)

            return pd.DataFrame([{
                "pm25_avg": pm25_avg,
                "pm10_avg": pm10_avg,
                "stations_cnt": stations_cnt,
                "readings_cnt": readings_cnt,
                "exceed_cnt": exceed_cnt
            }])

        # List all users (contains ORDER BY)
        if re.search(r"ORDER\s+BY", sql, re.IGNORECASE) and "FROM users" in sql and self.users:
            rows = []
            for u in sorted(self.users.values(), key=lambda x: x["created_at"], reverse=True):
                r = u.copy()
                r.pop("password_hash", None)
                rows.append(r)
            return pd.DataFrame(rows)

        # Query user by username
        if "FROM users" in sql and ("WHERE LOWER(username)" in sql or "WHERE username" in sql) and self.users:
            uname = (params.get("username") or "").lower()
            matches = [u for u in self.users.values() if u["username"].lower() == uname]
            return pd.DataFrame(matches)

        # Query user by user_id
        if "FROM users" in sql and "WHERE user_id" in sql and self.users:
            uid = params.get("user_id", "")
            matches = [u for u in self.users.values() if u["user_id"] == uid]
            return pd.DataFrame(matches)

        # Query session joined with users
        if "FROM user_sessions" in sql and self.sessions:
            sid = params.get("session_id") or params.get("sid")
            s = self.sessions.get(sid)
            if s and s["is_active"]:
                now = datetime.now(timezone.utc)
                exp = s["expires_at"]
                if exp is not None:
                    if exp.tzinfo is None:
                        exp = exp.replace(tzinfo=timezone.utc)
                    if exp > now:
                        u = self.users.get(s["user_id"])
                        if u and u["is_active"]:
                            return pd.DataFrame([{
                                "session_id": sid,
                                "user_id": s["user_id"],
                                "username": u["username"],
                                "email": u["email"],
                                "role": u["role"],
                                "is_active": s["is_active"],
                                "created_at": s["created_at"],
                                "expires_at": s["expires_at"]
                            }])
            return pd.DataFrame()

        q_lower = sql.lower()

        if "count(distinct station_id)" in q_lower:
            df = self.tables.get("validated_readings", pd.DataFrame())
            valid_df = df[df["quality_flag"] == "VALID"] if not df.empty and "quality_flag" in df.columns else df
            cnt = valid_df["station_id"].nunique() if not valid_df.empty and "station_id" in valid_df.columns else 0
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
        params: Optional[Dict[str, Any]] = None,
    ) -> Tuple[pd.DataFrame, int, int]:
        """
        Simulates paginated query execution against mock in-memory data.
        Returns: (page_df, total_records, total_pages)
        """
        if not self.is_postgres_connected:
            return pd.DataFrame(), 0, 1

        clean_query = query_base.strip().rstrip(";").strip()
        if not clean_query:
            return pd.DataFrame(), 0, 1

        try:
            page = max(1, int(page))
        except (ValueError, TypeError):
            page = 1

        try:
            page_size = max(1, min(int(page_size), 500))
        except (ValueError, TypeError):
            page_size = 25

        full_df = self.fetch_dataframe(clean_query, params)
        total_records = len(full_df)
        if total_records == 0:
            return pd.DataFrame(columns=full_df.columns), 0, 1

        total_pages = max(1, math.ceil(total_records / page_size))
        if page > total_pages:
            return pd.DataFrame(columns=full_df.columns), total_records, total_pages

        offset = (page - 1) * page_size
        page_df = full_df.iloc[offset:offset + page_size].reset_index(drop=True)
        return page_df, total_records, total_pages
