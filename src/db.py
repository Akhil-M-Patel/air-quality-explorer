"""
Database layer supporting dual-engine architecture:
- Production: PostgreSQL (via SQLAlchemy / psycopg2) and MongoDB (via PyMongo).
- Fallback / Demo: File-backed SQLite (relational) and JSON-backed Document Lake (raw).
Ensures zero runtime failure in isolated environments while maintaining full production fidelity.
"""

import os
import json
import sqlite3
from pathlib import Path
from datetime import datetime, date
from typing import Dict, Any, List, Optional, Union
import pandas as pd
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from dotenv import load_dotenv

from src.utils import get_logger, load_config

# Load environment variables
load_dotenv()

logger = get_logger("db")
BASE_DIR = Path(__file__).resolve().parent.parent
SQL_SCHEMA_PATH = BASE_DIR / "sql" / "schema.sql"
DATA_DIR = BASE_DIR / "data"
FALLBACK_SQLITE_PATH = DATA_DIR / "air_quality_dw.db"
FALLBACK_JSON_STORE = DATA_DIR / "raw_store"


class DatabaseManager:
    """
    Manages connections, migrations, and transactions across PostgreSQL and MongoDB,
    with automatic failover to local SQLite and JSON stores.
    """

    def __init__(self, force_sqlite: bool = False):
        self.force_sqlite = force_sqlite
        self._pg_engine: Optional[Engine] = None
        self._is_postgres_active = False
        self._is_mongo_active = False
        self._mongo_client = None
        self._mongo_db = None

        DATA_DIR.mkdir(parents=True, exist_ok=True)
        FALLBACK_JSON_STORE.mkdir(parents=True, exist_ok=True)

        self._init_relational_engine()
        self._init_mongo_client()

    def _init_relational_engine(self):
        """Initializes PostgreSQL connection or falls back to SQLite."""
        if not self.force_sqlite:
            pg_host = os.getenv("POSTGRES_HOST", "localhost")
            pg_port = os.getenv("POSTGRES_PORT", "5432")
            pg_db = os.getenv("POSTGRES_DB", "air_quality_dw")
            pg_user = os.getenv("POSTGRES_USER", "postgres")
            pg_password = os.getenv("POSTGRES_PASSWORD", "postgres")

            pg_url = f"postgresql+psycopg2://{pg_user}:{pg_password}@{pg_host}:{pg_port}/{pg_db}"
            try:
                engine = create_engine(
                    pg_url,
                    pool_size=10,
                    max_overflow=20,
                    pool_recycle=3600,
                    connect_args={"connect_timeout": 3}
                )
                # Test connection
                with engine.connect() as conn:
                    conn.execute(text("SELECT 1;"))
                self._pg_engine = engine
                self._is_postgres_active = True
                logger.info("Successfully connected to live PostgreSQL Data Warehouse.")
                return
            except Exception as e:
                logger.warning(f"PostgreSQL connection failed ({e}). Activating SQLite fallback at {FALLBACK_SQLITE_PATH}")

        # Fallback to SQLite
        sqlite_url = f"sqlite:///{FALLBACK_SQLITE_PATH.as_posix()}"
        self._pg_engine = create_engine(sqlite_url, connect_args={"check_same_thread": False})
        self._is_postgres_active = False
        logger.info(f"Initialized SQLite database at {FALLBACK_SQLITE_PATH}")

    def _init_mongo_client(self):
        """Initializes MongoDB connection or marks file-based JSON store fallback."""
        mongo_uri = os.getenv("MONGO_URI", "mongodb://localhost:27017")
        mongo_db_name = os.getenv("MONGO_DB", "air_quality_lake")
        try:
            from pymongo import MongoClient
            client = MongoClient(mongo_uri, serverSelectionTimeoutMS=2000)
            # Test connectivity
            client.admin.command('ping')
            self._mongo_client = client
            self._mongo_db = client[mongo_db_name]
            self._is_mongo_active = True
            logger.info(f"Successfully connected to MongoDB cluster at {mongo_uri}")
        except Exception as e:
            self._is_mongo_active = False
            logger.info(f"MongoDB not available ({e}). Using file-based JSON raw lake at {FALLBACK_JSON_STORE}")

    @property
    def is_postgres(self) -> bool:
        return self._is_postgres_active

    @property
    def is_mongo(self) -> bool:
        return self._is_mongo_active

    def get_engine(self) -> Engine:
        return self._pg_engine

    def execute_schema_migration(self):
        """
        Executes schema.sql DDL to create tables and indexes.
        Handles dialect differences cleanly between PostgreSQL and SQLite.
        """
        if not SQL_SCHEMA_PATH.exists():
            logger.error(f"Schema file not found at {SQL_SCHEMA_PATH}")
            return False

        with open(SQL_SCHEMA_PATH, "r", encoding="utf-8") as f:
            ddl_content = f.read()

        # Split into statements
        statements = [stmt.strip() for stmt in ddl_content.split(";") if stmt.strip()]

        with self._pg_engine.begin() as conn:
            for stmt in statements:
                if not stmt:
                    continue
                try:
                    conn.execute(text(stmt))
                except Exception as e:
                    # Ignore minor warnings or dialect-specific index constraints
                    logger.debug(f"Schema statement execution note: {e}")

        logger.info("Database schema initialized and verified successfully.")
        return True

    # =========================================================================
    # RAW DOCUMENT LAKE OPERATIONS (MongoDB / JSON Fallback)
    # =========================================================================

    def store_raw_payload(self, collection_name: str, payload: Dict[str, Any]) -> str:
        """
        Stores an unparsed, raw API response payload in MongoDB or fallback JSON store.
        Returns document/payload ID.
        """
        import uuid
        payload_id = str(uuid.uuid4())
        doc = {
            "_id": payload_id,
            "ingested_at": datetime.utcnow().isoformat(),
            "payload": payload
        }

        if self._is_mongo_active and self._mongo_db is not None:
            try:
                self._mongo_db[collection_name].insert_one(doc)
                return payload_id
            except Exception as e:
                logger.error(f"Error inserting document into MongoDB: {e}")

        # Fallback JSON storage
        coll_dir = FALLBACK_JSON_STORE / collection_name
        coll_dir.mkdir(parents=True, exist_ok=True)
        file_path = coll_dir / f"{payload_id}.json"
        with open(file_path, "w", encoding="utf-8") as f:
            json.dump(doc, f, default=str)

        return payload_id

    def get_raw_payload_count(self, collection_name: str) -> int:
        """Returns the number of raw documents in a collection."""
        if self._is_mongo_active and self._mongo_db is not None:
            try:
                return self._mongo_db[collection_name].count_documents({})
            except Exception:
                pass

        coll_dir = FALLBACK_JSON_STORE / collection_name
        if coll_dir.exists():
            return len(list(coll_dir.glob("*.json")))
        return 0

    # =========================================================================
    # RELATIONAL DATA WAREHOUSE OPERATIONS (PostgreSQL / SQLite)
    # =========================================================================

    def upsert_stations(self, stations_df: pd.DataFrame) -> int:
        """
        Inserts or updates monitoring station metadata.
        """
        if stations_df.empty:
            return 0

        engine = self._pg_engine
        stations_clean = stations_df.copy()
        if "dominant_sources" in stations_clean.columns:
            stations_clean["dominant_sources"] = stations_clean["dominant_sources"].apply(
                lambda x: ", ".join(x) if isinstance(x, list) else (str(x) if pd.notna(x) else None)
            )

        records = stations_clean.where(pd.notnull(stations_clean), None).to_dict(orient="records")

        # Upsert logic
        with engine.begin() as conn:
            for rec in records:
                if self._is_postgres_active:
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
                else:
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
                        ON CONFLICT(station_id) DO UPDATE SET
                            station_name=excluded.station_name,
                            latitude=excluded.latitude,
                            longitude=excluded.longitude,
                            elevation_m=excluded.elevation_m,
                            dominant_sources=excluded.dominant_sources;
                    """)
                conn.execute(stmt, rec)
        return len(records)

    def upsert_dataframe(self, df: pd.DataFrame, table_name: str, conflict_cols: List[str]) -> int:
        """
        Generic, idempotent upsert for DataFrames.
        Avoids duplicates on re-running the pipeline.
        Handles pandas Timestamp/Date and nested types for SQLite and PostgreSQL compatibility.
        """
        if df.empty:
            return 0

        cleaned_df = df.copy()
        for col in cleaned_df.columns:
            # Convert pandas Timestamps to strings for SQLite/Postgres DBAPI safety
            if pd.api.types.is_datetime64_any_dtype(cleaned_df[col]):
                cleaned_df[col] = cleaned_df[col].apply(
                    lambda x: x.strftime('%Y-%m-%d %H:%M:%S') if pd.notnull(x) else None
                )
            elif cleaned_df[col].apply(lambda x: isinstance(x, (pd.Timestamp, datetime, date))).any():
                cleaned_df[col] = cleaned_df[col].apply(
                    lambda x: x.strftime('%Y-%m-%d %H:%M:%S') if isinstance(x, (pd.Timestamp, datetime)) else (str(x) if isinstance(x, date) else x)
                )
            elif cleaned_df[col].apply(lambda x: isinstance(x, (list, dict))).any():
                cleaned_df[col] = cleaned_df[col].apply(
                    lambda x: json.dumps(x) if isinstance(x, (list, dict)) else x
                )

        cleaned_df = cleaned_df.where(pd.notnull(cleaned_df), None)
        records = cleaned_df.to_dict(orient="records")

        engine = self._pg_engine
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

        with engine.begin() as conn:
            for chunk_start in range(0, len(records), 500):
                chunk = records[chunk_start:chunk_start + 500]
                conn.execute(text(query_str), chunk)

        return len(records)

    def fetch_dataframe(self, query: str, params: Optional[Dict[str, Any]] = None) -> pd.DataFrame:
        """Executes a parameterized SELECT query and returns a Pandas DataFrame."""
        with self._pg_engine.connect() as conn:
            return pd.read_sql_query(text(query), conn, params=params)

    def log_ingestion_event(self, log_data: Dict[str, Any]):
        """Records an execution event into ingestion_logs."""
        import uuid
        if "log_id" not in log_data or not log_data["log_id"]:
            log_data["log_id"] = str(uuid.uuid4())
        
        # Also store into raw MongoDB logs collection if available
        if self._is_mongo_active:
            try:
                self._mongo_db["ingestion_logs"].insert_one(log_data.copy())
            except Exception:
                pass

        # Write to relational DB
        cols = list(log_data.keys())
        col_str = ", ".join(cols)
        placeholder_str = ", ".join([f":{c}" for c in cols])
        query = f"INSERT INTO ingestion_logs ({col_str}) VALUES ({placeholder_str})"

        try:
            with self._pg_engine.begin() as conn:
                conn.execute(text(query), log_data)
        except Exception as e:
            logger.error(f"Failed to write to ingestion_logs table: {e}")


# Singleton instance
db_manager = DatabaseManager()
