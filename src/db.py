import os
import json
import math
from pathlib import Path
from datetime import datetime, timezone
from typing import Dict, Any, List, Optional, Tuple
import pandas as pd
from sqlalchemy import bindparam, create_engine, text
from sqlalchemy.engine import Engine
from dotenv import load_dotenv

from src.utils import get_logger

load_dotenv()


def _load_streamlit_secrets() -> None:
    """Expose Community Cloud secrets as environment variables before connecting."""
    try:
        import streamlit as st

        for key in (
            "DATABASE_URL", "POSTGRES_SSLMODE", "MONGO_URI", "MONGO_DB",
            "OPENAQ_API_KEY", "ADMIN_ACCESS_CODE",
        ):
            if key in st.secrets and key not in os.environ:
                os.environ[key] = str(st.secrets[key])
    except Exception:
        # Local scripts and tests can continue using .env or normal environment variables.
        pass


_load_streamlit_secrets()
logger = get_logger("db")

BASE_DIR = Path(__file__).resolve().parent.parent
SQL_SCHEMA_PATH = BASE_DIR / "sql" / "schema.sql"


class DatabaseManager:
    """
    Manages connections, schema migrations, and transactions strictly across
    PostgreSQL (Relational DW) and MongoDB (Raw Lake).
    """

    def __init__(self):
        self._pg_engine: Optional[Engine] = None
        self._pg_connected: bool = False
        self._pg_error_msg: str = ""

        self._mongo_client = None
        self._mongo_db = None
        self._mongo_connected: bool = False
        self._mongo_error_msg: str = ""

        self.init_postgres()
        self.init_mongodb()

    def init_postgres(self):
        """Initializes and tests PostgreSQL connection supporting DATABASE_URL and SSL."""
        from urllib.parse import urlparse, parse_qs, urlencode, urlunparse, quote_plus

        database_url = os.getenv("DATABASE_URL")
        pg_sslmode = os.getenv("POSTGRES_SSLMODE")

        if database_url and database_url.strip():
            raw_url = database_url.strip()
            # Normalize scheme to postgresql+psycopg2://
            if raw_url.startswith("postgres://"):
                raw_url = "postgresql+psycopg2://" + raw_url[len("postgres://"):]
            elif raw_url.startswith("postgresql://"):
                raw_url = "postgresql+psycopg2://" + raw_url[len("postgresql://"):]

            parsed = urlparse(raw_url)
            query_params = parse_qs(parsed.query)

            # Auto-inject sslmode=require for remote hosts unless locally running
            is_local = parsed.hostname in ("localhost", "127.0.0.1", None)
            if "sslmode" not in query_params:
                if pg_sslmode:
                    query_params["sslmode"] = [pg_sslmode]
                elif not is_local:
                    query_params["sslmode"] = ["require"]

            if query_params:
                new_query = urlencode(query_params, doseq=True)
                pg_url = urlunparse(parsed._replace(query=new_query))
            else:
                pg_url = raw_url

            target_desc = f"{parsed.hostname or 'unknown'}:{parsed.port or 5432}/{parsed.path.lstrip('/')}"
        else:
            pg_host = os.getenv("POSTGRES_HOST", "localhost")
            pg_port = os.getenv("POSTGRES_PORT", "5432")
            pg_db = os.getenv("POSTGRES_DB", "air_quality_dw")
            pg_user = os.getenv("POSTGRES_USER", "postgres")
            pg_password = os.getenv("POSTGRES_PASSWORD", "")

            user_enc = quote_plus(pg_user)
            pass_enc = quote_plus(pg_password)
            base_url = f"postgresql+psycopg2://{user_enc}:{pass_enc}@{pg_host}:{pg_port}/{pg_db}"

            is_local = pg_host in ("localhost", "127.0.0.1")
            ssl_to_use = pg_sslmode or ("require" if not is_local else None)
            pg_url = f"{base_url}?sslmode={ssl_to_use}" if ssl_to_use else base_url
            target_desc = f"{pg_db} on {pg_host}:{pg_port}"

        try:
            engine = create_engine(
                pg_url,
                pool_size=10,
                max_overflow=20,
                pool_recycle=3600,
                connect_args={"connect_timeout": 5}
            )
            # Test connectivity
            with engine.connect() as conn:
                conn.execute(text("SELECT 1;"))
            self._pg_engine = engine
            self._pg_connected = True
            self._pg_error_msg = ""
            logger.info(f"Connected successfully to PostgreSQL Data Warehouse ({target_desc}).")
        except Exception as e:
            # If database does not exist, attempt to auto-create it via postgres default db
            if "does not exist" in str(e).lower() and not database_url:
                try:
                    logger.info(f"PostgreSQL database '{pg_db}' does not exist. Attempting creation...")
                    import psycopg2
                    from psycopg2.extensions import ISOLATION_LEVEL_AUTOCOMMIT
                    admin_conn = psycopg2.connect(
                        host=pg_host, port=pg_port, user=pg_user, password=pg_password, dbname="postgres"
                    )
                    admin_conn.set_isolation_level(ISOLATION_LEVEL_AUTOCOMMIT)
                    with admin_conn.cursor() as cur:
                        cur.execute(f'CREATE DATABASE "{pg_db}";')
                    admin_conn.close()
                    # Reconnect
                    engine = create_engine(
                        pg_url,
                        pool_size=10,
                        max_overflow=20,
                        pool_recycle=3600,
                        connect_args={"connect_timeout": 5}
                    )
                    with engine.connect() as conn:
                        conn.execute(text("SELECT 1;"))
                    self._pg_engine = engine
                    self._pg_connected = True
                    self._pg_error_msg = ""
                    logger.info(f"Created and connected to PostgreSQL Data Warehouse ({target_desc}).")
                    return
                except Exception as create_err:
                    logger.warning(f"Failed to auto-create PostgreSQL database '{pg_db}': {create_err}")

            self._pg_engine = None
            self._pg_connected = False
            self._pg_error_msg = str(e)
            logger.warning(f"PostgreSQL connection offline or failed: {e}")

    def init_mongodb(self):
        """Initializes and tests MongoDB connection with safe Atlas ping and lake fallback."""
        mongo_uri = os.getenv("MONGO_URI", "mongodb://localhost:27017")
        mongo_db_name = os.getenv("MONGO_DB", "air_quality_lake")
        mongo_target = "configured MongoDB deployment"
        try:
            from urllib.parse import urlparse
            parsed_uri = urlparse(mongo_uri.replace("mongodb+srv://", "mongodb://", 1))
            if parsed_uri.hostname:
                mongo_target = parsed_uri.hostname
        except Exception:
            pass
        try:
            from pymongo import MongoClient
            client = MongoClient(mongo_uri, serverSelectionTimeoutMS=3000)

            # Safe ping: probe target database first, then fallback to admin
            try:
                client[mongo_db_name].command('ping')
            except Exception:
                client.admin.command('ping')
            self._mongo_client = client

            active_db_name = mongo_db_name
            # Guard against scoped Atlas accounts lacking cluster listDatabases privilege
            try:
                db_names = client.list_database_names()
                if mongo_db_name not in db_names and "aq_raw" in db_names:
                    logger.info(f"MongoDB database '{mongo_db_name}' not yet populated; falling back to authentic lake database 'aq_raw'.")
                    active_db_name = "aq_raw"
                elif mongo_db_name in db_names:
                    try:
                        colls = client[mongo_db_name].list_collection_names()
                        has_docs = False
                        if colls:
                            for c in colls:
                                if client[mongo_db_name][c].count_documents({}) > 0:
                                    has_docs = True
                                    break
                        if not has_docs and "aq_raw" in db_names:
                            logger.info(f"MongoDB database '{mongo_db_name}' has 0 records; falling back to authentic lake database 'aq_raw'.")
                            active_db_name = "aq_raw"
                    except Exception:
                        pass
            except Exception as perm_err:
                logger.debug(f"MongoDB cluster listDatabases not permitted (scoped user); using '{mongo_db_name}' directly: {perm_err}")
                active_db_name = mongo_db_name

            self._mongo_db = client[active_db_name]
            self._mongo_connected = True
            self._mongo_error_msg = ""
            logger.info(
                "Connected successfully to MongoDB cluster at %s (Active Lake Database: %s).",
                mongo_target,
                active_db_name,
            )
        except Exception as e:
            self._mongo_client = None
            self._mongo_db = None
            self._mongo_connected = False
            self._mongo_error_msg = str(e)
            logger.warning(f"MongoDB connection offline or failed: {e}")

    @property
    def mongo_client(self):
        return self._mongo_client

    @property
    def mongo_db(self):
        return self._mongo_db

    @property
    def is_postgres_connected(self) -> bool:
        return self._pg_connected

    @property
    def postgres_error(self) -> str:
        return self._pg_error_msg

    @property
    def is_mongo_connected(self) -> bool:
        return self._mongo_connected

    @property
    def mongo_error(self) -> str:
        return self._mongo_error_msg

    def get_engine(self) -> Optional[Engine]:
        return self._pg_engine

    def execute_schema_migration(self) -> bool:
        """Executes PostgreSQL schema.sql DDL to create tables and indexes."""
        if not self._pg_connected or self._pg_engine is None:
            logger.error("Cannot execute schema migration: PostgreSQL is not connected.")
            return False

        if not SQL_SCHEMA_PATH.exists():
            logger.error(f"Schema file not found at {SQL_SCHEMA_PATH}")
            return False

        with open(SQL_SCHEMA_PATH, "r", encoding="utf-8") as f:
            ddl_content = f.read()

        def is_executable_sql(stmt: str) -> bool:
            lines = [line.strip() for line in stmt.splitlines()]
            code_lines = [l for l in lines if l and not l.startswith("--")]
            return len(code_lines) > 0

        statements = [stmt.strip() for stmt in ddl_content.split(";") if is_executable_sql(stmt.strip())]

        current_stmt = ""
        try:
            with self._pg_engine.begin() as conn:
                for stmt in statements:
                    current_stmt = stmt
                    conn.execute(text(stmt))
            logger.info("PostgreSQL schema initialized and verified successfully.")
            return True
        except Exception as e:
            logger.error(f"PostgreSQL schema migration failed: {e} | On statement: {current_stmt[:120]}...")
            return False

    # =========================================================================
    # RAW DOCUMENT LAKE OPERATIONS (MongoDB)
    # =========================================================================

    def store_raw_payload(self, collection_name: str, payload: Dict[str, Any]) -> str:
        """
        Stores an unparsed, raw API response payload directly in MongoDB.
        Returns the generated document payload ID.
        """
        import uuid
        payload_id = str(uuid.uuid4())
        doc = {
            "_id": payload_id,
            "ingested_at": datetime.now(timezone.utc).isoformat(),
            "payload": payload
        }

        if self._mongo_connected and self._mongo_db is not None:
            try:
                self._mongo_db[collection_name].insert_one(doc)
                return payload_id
            except Exception as e:
                logger.error(f"Failed to insert raw payload into MongoDB collection '{collection_name}': {e}")
                return payload_id
        else:
            logger.warning(f"MongoDB offline. Raw payload {payload_id} could not be persisted.")
            return payload_id

    def get_raw_payload_count(self, collection_name: str) -> int:
        """Returns the number of raw documents in a MongoDB collection."""
        if self._mongo_connected and self._mongo_db is not None:
            try:
                cnt = self._mongo_db[collection_name].count_documents({})
                if cnt == 0 and collection_name == "raw_measurements":
                    try:
                        if "raw_openaq" in self._mongo_db.list_collection_names():
                            cnt = self._mongo_db["raw_openaq"].count_documents({})
                    except Exception:
                        pass
                return cnt
            except Exception:
                return 0
        return 0

    def get_raw_collection_count(self, collection_name: str) -> int:
        """
        Alias for get_raw_payload_count to satisfy dashboard callers.
        Returns the number of raw documents in a MongoDB collection.
        """
        return self.get_raw_payload_count(collection_name)

    def get_latest_raw_payload(self, collection_name: str) -> Optional[Dict[str, Any]]:
        """Returns the most recent raw payload document from a MongoDB collection."""
        if self._mongo_connected and self._mongo_db is not None:
            try:
                col = self._mongo_db[collection_name]
                doc = col.find_one(sort=[("ingested_at", -1)])
                if not doc:
                    doc = col.find_one(sort=[("_id", -1)])
                if not doc and collection_name == "raw_measurements" and "raw_openaq" in self._mongo_db.list_collection_names():
                    doc = self._mongo_db["raw_openaq"].find_one(sort=[("_id", -1)])
                if doc and "_id" in doc:
                    doc["_id"] = str(doc["_id"])
                return doc
            except Exception as e:
                logger.error(f"Failed to fetch latest raw payload from {collection_name}: {e}")
                return None
        return None

    # =========================================================================
    # RELATIONAL DATA WAREHOUSE OPERATIONS (PostgreSQL)
    # =========================================================================

    def upsert_stations(self, stations_df: pd.DataFrame) -> int:
        """Inserts or updates monitoring station metadata in PostgreSQL."""
        if stations_df.empty or not self._pg_connected or self._pg_engine is None:
            return 0

        stations_clean = stations_df.copy()
        if "dominant_sources" in stations_clean.columns:
            stations_clean["dominant_sources"] = stations_clean["dominant_sources"].apply(
                lambda x: ", ".join(x) if isinstance(x, list) else (str(x) if pd.notna(x) else None)
            )

        records = stations_clean.where(pd.notnull(stations_clean), None).to_dict(orient="records")

        stmt = text("""
            INSERT INTO stations (
                station_id, station_name, city, state, country,
                latitude, longitude, elevation_m, location_type,
                associated_weather_station, installation_date, dominant_sources
            ) VALUES (
                :station_id, :station_name, :city, :state, :country,
                :latitude, :longitude, :elevation_m, :location_type,
                :associated_weather_station, :installation_date, :dominant_sources
            )
            ON CONFLICT (station_id) DO UPDATE SET
                station_name = EXCLUDED.station_name,
                latitude = EXCLUDED.latitude,
                longitude = EXCLUDED.longitude,
                elevation_m = EXCLUDED.elevation_m,
                dominant_sources = EXCLUDED.dominant_sources,
                updated_at = CURRENT_TIMESTAMP;
        """)

        with self._pg_engine.begin() as conn:
            conn.execute(stmt, records)
        return len(records)

    def remove_non_openaq_data(self) -> int:
        """Remove legacy demo records while preserving OpenAQ-ingested data."""
        if not self._pg_connected or self._pg_engine is None:
            return 0

        with self._pg_engine.begin() as conn:
            demo_station_ids = "SELECT station_id FROM stations WHERE station_id NOT LIKE 'OPENAQ-%'"
            statements = [
                f"DELETE FROM exceedances WHERE station_id IN ({demo_station_ids})",
                f"DELETE FROM daily_summary WHERE station_id IN ({demo_station_ids})",
                f"DELETE FROM hourly_summary WHERE station_id IN ({demo_station_ids})",
                f"DELETE FROM validated_readings WHERE station_id IN ({demo_station_ids})",
                f"DELETE FROM unmatched_records WHERE station_id IN ({demo_station_ids})",
                "DELETE FROM stations WHERE station_id NOT LIKE 'OPENAQ-%'",
            ]
            removed = sum(max(0, conn.execute(text(statement)).rowcount or 0) for statement in statements)
        return removed

    def upsert_dataframe(self, df: pd.DataFrame, table_name: str, conflict_cols: List[str]) -> int:
        """
        Generic, idempotent upsert for DataFrames into PostgreSQL.
        Prevents duplicates on pipeline re-runs.
        """
        if df.empty or not self._pg_connected or self._pg_engine is None:
            return 0

        cleaned_df = df.copy()
        for col in cleaned_df.columns:
            if cleaned_df[col].apply(lambda x: isinstance(x, (list, dict))).any():
                cleaned_df[col] = cleaned_df[col].apply(lambda x: json.dumps(x) if isinstance(x, (list, dict)) else x)

        cleaned_df = cleaned_df.where(pd.notnull(cleaned_df), None)
        records = cleaned_df.to_dict(orient="records")
        if not records:
            return 0

        cols = list(records[0].keys())
        col_names = ", ".join(cols)
        val_placeholders = ", ".join([f":{c}" for c in cols])
        conflict_str = ", ".join(conflict_cols)

        update_cols = [c for c in cols if c not in conflict_cols]
        if update_cols:
            update_assignments = ", ".join([f"{c} = EXCLUDED.{c}" for c in update_cols])
            conflict_action = f"DO UPDATE SET {update_assignments}"
        else:
            conflict_action = "DO NOTHING"

        query_str = f"""
            INSERT INTO {table_name} ({col_names})
            VALUES ({val_placeholders})
            ON CONFLICT ({conflict_str}) {conflict_action};
        """

        with self._pg_engine.begin() as conn:
            for chunk_start in range(0, len(records), 500):
                chunk = records[chunk_start:chunk_start + 500]
                conn.execute(text(query_str), chunk)

        return len(records)

    def delete_exceedances_for_daily_summaries(self, daily_summary_ids: List[str]) -> int:
        """Clear prior outcomes before re-evaluating the same station-days."""
        if not daily_summary_ids or not self._pg_connected or self._pg_engine is None:
            return 0

        statement = text(
            "DELETE FROM exceedances WHERE daily_summary_id IN :daily_summary_ids"
        ).bindparams(bindparam("daily_summary_ids", expanding=True))
        with self._pg_engine.begin() as conn:
            result = conn.execute(statement, {"daily_summary_ids": daily_summary_ids})
        return max(0, result.rowcount or 0)

    def fetch_dataframe(self, query: str, params: Optional[Dict[str, Any]] = None) -> pd.DataFrame:
        """Executes a parameterized SQL query against PostgreSQL and returns a DataFrame."""
        if not self._pg_connected or self._pg_engine is None:
            return pd.DataFrame()

        try:
            with self._pg_engine.connect() as conn:
                return pd.read_sql_query(text(query), conn, params=params)
        except Exception as e:
            logger.error(f"PostgreSQL query execution failed: {e}")
            return pd.DataFrame()

    def fetch_paginated(
        self,
        query_base: str,
        page: int = 1,
        page_size: int = 25,
        params: Optional[Dict[str, Any]] = None,
    ) -> Tuple[pd.DataFrame, int, int]:
        """
        Executes a paginated query against PostgreSQL using LIMIT and OFFSET.

        Args:
            query_base: SQL query without LIMIT/OFFSET or trailing semicolon.
            page: 1-indexed page number (clamped to >= 1).
            page_size: Number of records per page (clamped to 1..500).
            params: Bind parameters for the query.

        Returns:
            Tuple[pd.DataFrame, int, int]: (page_df, total_records, total_pages)
        """
        if not self._pg_connected or self._pg_engine is None:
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

        exec_params = dict(params) if params else {}
        count_query = f"SELECT COUNT(*) AS total_count FROM ({clean_query}) AS _count_subquery"

        try:
            with self._pg_engine.connect() as conn:
                count_df = pd.read_sql_query(text(count_query), conn, params=exec_params)
                total_records = 0
                if not count_df.empty:
                    val = count_df.iloc[0].iloc[0]
                    total_records = int(val) if pd.notna(val) else 0

                if total_records == 0:
                    return pd.DataFrame(), 0, 1

                total_pages = max(1, math.ceil(total_records / page_size))

                if page > total_pages:
                    empty_query = f"{clean_query} LIMIT 0"
                    empty_df = pd.read_sql_query(text(empty_query), conn, params=exec_params)
                    return empty_df, total_records, total_pages

                offset = (page - 1) * page_size
                exec_params["limit"] = page_size
                exec_params["offset"] = offset

                paginated_query = f"{clean_query} LIMIT :limit OFFSET :offset"
                page_df = pd.read_sql_query(text(paginated_query), conn, params=exec_params)
                return page_df, total_records, total_pages

        except Exception as e:
            logger.error(f"PostgreSQL paginated query execution failed: {e}")
            return pd.DataFrame(), 0, 1

    def log_ingestion_event(self, log_data: Dict[str, Any]):
        """Records an execution event into ingestion_logs in both PostgreSQL and MongoDB."""
        import uuid
        if "log_id" not in log_data or not log_data["log_id"]:
            log_data["log_id"] = str(uuid.uuid4())

        # Persist in MongoDB
        if self._mongo_connected and self._mongo_db is not None:
            try:
                self._mongo_db["ingestion_audit_logs"].insert_one(log_data.copy())
            except Exception:
                pass

        # Persist in PostgreSQL
        if self._pg_connected and self._pg_engine is not None:
            cols = list(log_data.keys())
            col_str = ", ".join(cols)
            placeholder_str = ", ".join([f":{c}" for c in cols])
            query = f"INSERT INTO ingestion_logs ({col_str}) VALUES ({placeholder_str})"
            try:
                with self._pg_engine.begin() as conn:
                    conn.execute(text(query), log_data)
            except Exception as e:
                logger.error(f"Failed to record ingestion log in PostgreSQL: {e}")


# Global Singleton Database Manager instance
db_manager = DatabaseManager()
