"""
Pipeline Execution CLI Runner
Executes the end-to-end Air Quality Exposure data engineering pipeline.
Supports demo mode (using generated sample datasets) and live API ingestion mode.
"""

import sys
import argparse
from pathlib import Path
from datetime import datetime

# Add project root to sys.path
BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

import pandas as pd
from src.utils import get_logger
from src.pipeline import PipelineOrchestrator

logger = get_logger("run_pipeline")


def main():
    parser = argparse.ArgumentParser(description="Air Quality Exposure Pattern Explorer Pipeline Runner")
    parser.add_argument("--demo", action="store_true", default=True, help="Run in synthetic demo mode using sample data")
    parser.add_argument("--live", action="store_true", help="Attempt live API ingestion from OpenAQ & Open-Meteo")
    parser.add_argument("--start-date", type=str, default=None, help="Start date in YYYY-MM-DD")
    parser.add_argument("--end-date", type=str, default=None, help="End date in YYYY-MM-DD")
    parser.add_argument("--stations", nargs="+", default=None, help="Subset of station IDs to process")
    parser.add_argument("--spark", action="store_true", help="Execute using PySpark distributed engine")
    args = parser.parse_args()

    is_live = args.live

    print("==================================================================")
    print("Air Quality Exposure Pattern Explorer — Data Pipeline Runner")
    print(f"Mode: {'LIVE API INGESTION' if is_live else 'DEMONSTRATION (Sample Data)'}")
    print(f"Execution Engine: {'PySpark' if args.spark else 'Standard Engine'}")
    print("==================================================================")

    orchestrator = PipelineOrchestrator()

    raw_aq_records = None
    raw_weather_records = None

    if not is_live:
        sample_aq_path = BASE_DIR / "data" / "sample_air_quality.csv"
        sample_w_path = BASE_DIR / "data" / "sample_weather.csv"

        if not sample_aq_path.exists() or not sample_w_path.exists():
            print("[*] Sample data files not found. Auto-generating fresh sample datasets...")
            from scripts.generate_sample_data import generate_sample_datasets
            generate_sample_datasets()

        print(f"[*] Loading sample air quality data from {sample_aq_path}...")
        raw_aq_records = pd.read_csv(sample_aq_path).to_dict(orient="records")

        print(f"[*] Loading sample weather data from {sample_w_path}...")
        raw_weather_records = pd.read_csv(sample_w_path).to_dict(orient="records")

    # Run the orchestrator
    print("[*] Executing pipeline stages (Ingest -> Standardize -> Validate -> Weather Match -> Aggregate -> Persist)...")
    result = orchestrator.run_pipeline(
        start_date=args.start_date,
        end_date=args.end_date,
        stations_to_run=args.stations,
        raw_aq_records=raw_aq_records,
        raw_weather_records=raw_weather_records,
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
        print(f"Completeness / Validity Rate: {dq.get('valid_pct')}%")
        print(f"Valid Records:                {dq.get('valid_records'):,}")
        print(f"Out-of-Range Flags:           {dq.get('out_of_range_count'):,}")
        print(f"Missing Value Flags:          {dq.get('missing_value_count'):,}")
        print(f"Stuck Sensor Flags:           {dq.get('stuck_sensor_count'):,}")
        print(f"Missing Interval Records:     {dq.get('missing_interval_count'):,}")
        print(f"Duplicate Observations:       {dq.get('duplicate_count'):,}")

        wm = result.get("weather_matching", {})
        print("\n--- Weather Integration ---")
        print(f"Weather Match Success Rate:   {wm.get('match_rate_pct')}%")
        print(f"Successfully Matched:         {wm.get('successfully_matched'):,}")
        print(f"Unmatched Records:            {wm.get('unmatched_records'):,}")
        print("==================================================================")
    else:
        print(f"Pipeline Error: {result.get('error')}")


if __name__ == "__main__":
    main()
