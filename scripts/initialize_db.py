"""
Database Initialization and Migration Script
Executes PostgreSQL schema migrations and creates tables and B-tree indexes.
Station metadata is created only from locations returned by OpenAQ during
ingestion.
"""

import sys
from pathlib import Path

# Add project root to sys.path
BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

from src.utils import get_logger
from src.db import db_manager

logger = get_logger("init_db")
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
    print("[2/2] Removing legacy demo records...")
    removed_count = db_manager.remove_non_openaq_data()
    print(f"[+] Removed {removed_count} non-OpenAQ records.")

    print("==================================================================")
    print("Database is ready for OpenAQ ingestion and queries!")
    print("==================================================================")
    return True


if __name__ == "__main__":
    initialize_database()
