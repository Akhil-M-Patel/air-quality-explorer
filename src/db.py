"""
Database Layer for Air Quality Exposure Pattern Explorer
Strictly integrates:
- PostgreSQL: Cleaned, standardized, validated, and aggregated relational Data Warehouse.
- MongoDB: Unparsed raw JSON API payloads and semi-structured telemetry data lake.
No SQLite fallback is used.
"""

import os
import json
from pathlib import Path
from datetime import datetime, date
from typing import Dict, Any, List, Optional, Tuple
import pandas as pd
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from dotenv import load_dotenv

from src.utils import get_logger

load_dotenv()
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
        """Initializes and tests PostgreSQL connection."""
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
                connect_args={"connect_timeout": 5}
            )
            # Test connectivity
            with engine.connect() as conn:
                conn.execute(text("SELECT 1;"))
            self._pg_engine = engine
            self._pg_connected = True
            self._pg_error_msg = ""
            logger.info(f"Connected successfully to PostgreSQL Data Warehouse ({pg_db} on {pg_host}:{pg_port}).")
        except Exception as e:
            self._pg_engine = None
            self._pg_connected = False
            self._pg_error_msg = str(e)
            logger.warning(f"PostgreSQL connection offline or failed: {e}")

    def init_mongodb(self):
        """Initializes and tests MongoDB connection."""
        mongo_uri = os.getenv("MONGO_URI", "mongodb://localhost:27017")
        mongo_db_name = os.getenv("MONGO_DB", "air_quality_lake")
        try:
            from pymongo import MongoClient
            client = MongoClient(mongo_uri, serverSelectionTimeoutMS=3000)
            # Test cluster ping
            client.admin.command('ping')
            self._mongo_client = client
            self._mongo_db = client[mongo_db_name]
            self._mongo_connected = True
            self._mongo_error_msg = ""
            logger.info(f"Connected successfully to MongoDB cluster at {mongo_uri} (Database: {mongo_db_name}).")
        except Exception as e:
            self._mongo_client = None
            self._mongo_db = None
            self._mongo_connected = False
            self._mongo_error_msg = str(e)
            logger.warning(f"MongoDB connection offline or failed: {e}")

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

        statements = [stmt.strip() for stmt in ddl_content.split(";") if stmt.strip()]

        try:
            with self._pg_engine.begin() as conn:
                for stmt in statements:
                    conn.execute(text(stmt))
            logger.info("PostgreSQL schema initialized and verified successfully.")
            return True
        except Exception as e:
            logger.error(f"PostgreSQL schema migration failed: {e}")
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
            "ingested_at": datetime.utcnow().isoformat(),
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
                return self._mongo_db[collection_name].count_documents({})
            except Exception:
                return 0
        return 0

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
            for rec in records:
                conn.execute(stmt, rec)
        return len(records)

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

    def log_ingestion_event(self, log_data: Dict[str, Any]):
        """Records an execution event into ingestion_logs in both PostgreSQL and MongoDB."""
        import uuid
        if "log_id" not in log_data or not log_data["log_id"]:
            log_data["log_id"] = str(uuid.uuid4())

        # Persist in MongoDB
        if self._mongo_connected and self._mongo_db is not None:
            try:
                self._mongo_db["ingestion_logs"].insert_one(log_data.copy())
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
