"""
Pipeline Execution CLI Runner
Executes the live end-to-end Air Quality Exposure data engineering pipeline.
Fetches authentic observations from OpenAQ API and Open-Meteo Weather API,
storing raw JSON payloads in MongoDB and validated data in PostgreSQL.
"""

import sys
import argparse
from pathlib import Path

# Add project root to sys.path
BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

from src.utils import get_logger
from src.pipeline import PipelineOrchestrator
from src.db import db_manager

logger = get_logger("run_pipeline")


def main():
    parser = argparse.ArgumentParser(description="Air Quality Exposure Pattern Explorer Pipeline Runner")
    parser.add_argument("--start-date", type=str, default=None, help="Start date in YYYY-MM-DD")
    parser.add_argument("--end-date", type=str, default=None, help="End date in YYYY-MM-DD")
    parser.add_argument("--stations", nargs="+", default=None, help="Subset of station IDs to process")
    parser.add_argument("--city", type=str, default="Pune", help="City region to query (default: Pune)")
    parser.add_argument("--spark", action="store_true", help="Execute using PySpark distributed engine")
    args = parser.parse_args()

    print("==================================================================")
    print("Air Quality Exposure Pattern Explorer — Data Pipeline Runner")
    print("Target Sources: OpenAQ REST API & Open-Meteo Surface Meteorology")
    print(f"Data Warehouse: PostgreSQL ({'Connected' if db_manager.is_postgres_connected else 'OFFLINE'})")
    print(f"Raw Lake:       MongoDB ({'Connected' if db_manager.is_mongo_connected else 'OFFLINE'})")
    print(f"Engine:         {'PySpark Distributed Engine' if args.spark else 'Standard Engine'}")
    print("==================================================================")

    if not db_manager.is_postgres_connected:
        print(f"[-] ERROR: PostgreSQL is unreachable ({db_manager.postgres_error}).")
        print("[-] Please ensure PostgreSQL service is active on port 5432.")
        sys.exit(1)

    orchestrator = PipelineOrchestrator()

    print("[*] Executing pipeline stages: Ingest -> Standardize -> Validate -> Weather Match -> Aggregate -> Store...")
    result = orchestrator.run_pipeline(
        start_date=args.start_date,
        end_date=args.end_date,
        stations_to_run=args.stations,
        city=args.city,
        use_spark=args.spark
    )

    print("\n==================================================================")
    print(f"Pipeline Result Status: {result.get('status')}")
    print("==================================================================")
    if result.get("status") == "SUCCESS":
        print(f"Batch Identifier:       {result.get('batch_id')}")
        print(f"Execution Duration:     {result.get('duration_seconds')} seconds")
        print(f"Raw Records Fetched:    {result.get('records_fetched'):,}")
        print(f"Validated Readings:     {result.get('validated_records'):,}")
        print(f"Hourly Aggregations:    {result.get('hourly_aggregates'):,}")
        print(f"Daily Aggregations:     {result.get('daily_aggregates'):,}")
        print(f"Exceedance Events:      {result.get('exceedance_records'):,}")

        dq = result.get("data_quality_audit", {})
        print("\n--- Data Quality Audit ---")
        print(f"Completeness Rate:      {dq.get('valid_pct')}%")
        print(f"Valid Observations:     {dq.get('valid_records'):,}")
        print(f"Out-of-Range Flags:     {dq.get('out_of_range_count'):,}")
        print(f"Missing Value Flags:    {dq.get('missing_value_count'):,}")
        print(f"Stuck Sensor Flags:     {dq.get('stuck_sensor_count'):,}")
        print(f"Missing Interval Gaps:  {dq.get('missing_interval_count'):,}")

        wm = result.get("weather_matching", {})
        print("\n--- Weather Integration ---")
        print(f"Weather Match Success:  {wm.get('match_rate_pct')}%")
        print(f"Successfully Matched:   {wm.get('successfully_matched'):,}")
        print(f"Unmatched Records:      {wm.get('unmatched_records'):,}")
        print("==================================================================")
    else:
        print(f"Pipeline Execution Notice: {result.get('message') or result.get('error')}")


if __name__ == "__main__":
    main()
