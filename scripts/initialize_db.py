"""
Database Initialization and Migration Script
Executes SQL schema migrations, verifies tables, and seeds monitoring stations.
"""

import sys
from pathlib import Path

# Add project root to path
BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

import pandas as pd
from src.utils import get_logger
from src.db import db_manager
STATIONS_CSV = BASE_DIR / "data" / "stations.csv"


def initialize_database():
    """
    Initializes PostgreSQL / SQLite database with required tables, indexes,
    and seeds station registry from data/stations.csv.
    """
    print("==================================================================")
    print("Air Quality Exposure Pattern Explorer — Database Initializer")
    print("==================================================================")

    # 1. Execute schema DDL
    print("[1/3] Executing schema migrations...")
    success = db_manager.execute_schema_migration()
    if not success:
        print("[-] Schema migration failed. Check logs.")
        return False
    print("[+] Schema migration completed successfully.")

    # 2. Seed station metadata
    print("[2/3] Seeding monitoring stations metadata...")
    if STATIONS_CSV.exists():
        st_df = pd.read_csv(STATIONS_CSV)
        seeded_count = db_manager.upsert_stations(st_df)
        print(f"[+] Successfully seeded {seeded_count} monitoring stations into stations table.")
    else:
        print(f"[-] Stations CSV not found at {STATIONS_CSV}")

    # 3. Verify tables and connectivity
    print("[3/3] Verifying database tables...")
    engine_name = "PostgreSQL" if db_manager.is_postgres else "SQLite (Fallback/Demo)"
    mongo_status = "Connected" if db_manager.is_mongo else "JSON-Lake Fallback"
    print(f"[*] Relational Engine: {engine_name}")
    print(f"[*] Raw Document Lake: {mongo_status}")

    try:
        tables_query = "SELECT count(*) as st_count FROM stations;"
        df = db_manager.fetch_dataframe(tables_query)
        print(f"[+] Database verification passed! Active stations in database: {df['st_count'].iloc[0]}")
    except Exception as e:
        print(f"[-] Verification query failed: {e}")
        return False

    print("==================================================================")
    print("Database is ready for pipeline ingestion and queries!")
    print("==================================================================")
    return True


if __name__ == "__main__":
    initialize_database()
