"""
Database Initialization and Migration Script
Executes PostgreSQL schema migrations, creates tables and B-tree indexes,
and seeds the monitoring station registry from data/stations.csv.
"""

import sys
from pathlib import Path

# Add project root to sys.path
BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

import pandas as pd
from src.utils import get_logger
from src.db import db_manager

logger = get_logger("init_db")
STATIONS_CSV = BASE_DIR / "data" / "stations.csv"


def initialize_database():
    print("==================================================================")
    print("Air Quality Exposure Pattern Explorer — Database Initializer")
    print(f"Target Relational DW: PostgreSQL ({'Connected' if db_manager.is_postgres_connected else 'OFFLINE'})")
    print(f"Target Raw Data Lake: MongoDB ({'Connected' if db_manager.is_mongo_connected else 'OFFLINE'})")
    print("==================================================================")

    if not db_manager.is_postgres_connected:
        print(f"[-] ERROR: PostgreSQL is unreachable ({db_manager.postgres_error}).")
        print("[-] Please ensure PostgreSQL is running on port 5432 and credentials in .env are correct.")
        return False

    # 1. Execute schema DDL in PostgreSQL
    print("[1/2] Executing schema migrations in PostgreSQL...")
    success = db_manager.execute_schema_migration()
    if not success:
        print("[-] Schema migration failed. Check logs.")
        return False
    print("[+] Schema migration completed successfully.")

    # 2. Seed station metadata
    print("[2/2] Seeding monitoring stations metadata...")
    if STATIONS_CSV.exists():
        st_df = pd.read_csv(STATIONS_CSV)
        seeded_count = db_manager.upsert_stations(st_df)
        print(f"[+] Successfully seeded {seeded_count} monitoring stations into PostgreSQL 'stations' table.")
    else:
        print(f"[-] Stations CSV not found at {STATIONS_CSV}")

    print("==================================================================")
    print("Database is ready for live pipeline ingestion and queries!")
    print("==================================================================")
    return True


if __name__ == "__main__":
    initialize_database()
