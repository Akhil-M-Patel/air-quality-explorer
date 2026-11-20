# Pipeline Documentation and Execution Guide
## Air Quality Exposure Pattern Explorer

### 1. Pipeline Execution Flow

The end-to-end data engineering pipeline is orchestrated by `src/pipeline.py` (`PipelineOrchestrator`) and exposed via both the CLI runner (`scripts/run_pipeline.py`) and the interactive Streamlit interface (`7. Pipeline Management`).

```
Raw Telemetry (OpenAQ API & Open-Meteo Weather API)
      │
      ▼
Stage 1: Ingestion & Raw Lake Storage (src/ingest.py)
  - Fetch authentic measurements via OpenAQ REST API (/v2/measurements)
  - Fetch synchronized surface weather from Open-Meteo Historical Archive
  - Persist unparsed JSON documents in MongoDB collections:
    • `raw_measurements`
    • `raw_weather`
    • `ingestion_audit_logs`
  - Record execution tracking batch_id and payload_id
      │
      ▼
Stage 2: Standardization Engine (src/standardize.py)
  - Canonicalize pollutant aliases (e.g. "PM 2.5", "pm25", "PM2.5" -> "pm25")
  - Chemical SATP molar-mass unit conversion:
    ppb/ppm converted to µg/m³ (CO converted to mg/m³) at 25 °C and 101.325 kPa
  - Normalize timestamps to ISO-8601 UTC and compute localized timestamps
      │
      ▼
Stage 3: Validation & QA Gatekeeper (src/validate.py)
  - Verify physical plausibility ranges [min, max] per pollutant
  - Detect stuck sensors / flatline sequences (≥ 6 invariant consecutive hours)
  - Detect temporal gaps and synthesize missing interval markers
  - Non-destructive tagging: VALID, OUT_OF_RANGE, MISSING_VALUE, STUCK_VALUE, INVALID_TIMESTAMP, DUPLICATE
      │
      ▼
Stage 4: Spatiotemporal Weather Integration (src/join_weather.py)
  - Calculate station-to-weather Haversine great-circle distances
  - Spatiotemporal gating: Max distance ≤ 15 km, max time delta ≤ ±30 min
  - Enrich matched air quality readings with ambient temperature, humidity, wind speed, wind direction, and precipitation
  - Route non-matching observations to `unmatched_records` table with explanatory diagnostic reasons
      │
      ▼
Stage 5: Aggregation & Exceedance Analytics (src/aggregate.py)
  - Hourly summary: pollutant means, minimums, maximums, and observation counts
  - Daily summary: enforce regulatory 18/24h (≥ 75%) completeness rule
  - Multi-standard exceedance detection:
    Evaluate daily averages against both CPCB Indian NAAQS (regulatory) and WHO 2021 (health guidance) thresholds
      │
      ▼
Stage 6: Idempotent Relational Persistence (src/db.py)
  - Upsert records into PostgreSQL Data Warehouse using `ON CONFLICT` clauses
  - Record execution audit metrics into `data_quality_reports` and `ingestion_logs`
```

---

### 2. CLI Execution Instructions

The pipeline can be executed directly from the terminal with various options:

```bash
# Run standard live ingestion pipeline (defaults to Pune region)
python scripts/run_pipeline.py

# Run with PySpark distributed transformation engine
python scripts/run_pipeline.py --spark

# Run for a specific date window
python scripts/run_pipeline.py --start-date 2026-10-01 --end-date 2026-11-15

# Run for a subset of monitoring stations
python scripts/run_pipeline.py --stations PUNE-SHIV PCMC-BHOS

# Specify a target municipal region
python scripts/run_pipeline.py --city Pune
```

---

### 3. Automated Database Initialization

To create schema tables, B-tree indexes, and seed Pune/PCMC monitoring station metadata:

```bash
python scripts/initialize_db.py
```

Prerequisites:
- PostgreSQL 13+ running on port `5432` with database `air_quality_dw`.
- MongoDB running on port `27017` with database `air_quality_lake`.

---

### 4. Automated Testing Suite

To execute the complete 22-test automated test suite across all pipeline stages:

```bash
pytest
```

All unit tests execute in an isolated environment without requiring active external network connections or running database servers.
