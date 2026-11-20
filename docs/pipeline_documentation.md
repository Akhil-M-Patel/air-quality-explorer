# Pipeline Documentation and Execution Guide
## Air Quality Exposure Pattern Explorer

### 1. Pipeline Execution Flow

The end-to-end data pipeline is orchestrated by `src/pipeline.py` (`PipelineOrchestrator`) and exposed via both CLI (`scripts/run_pipeline.py`) and the interactive Streamlit UI (`7. Pipeline Management`).

```
Raw Telemetry (OpenAQ / Open-Meteo / Demo Generator)
      │
      ▼
Stage 1: Ingest & Raw Lake Storage
  - Persist unparsed JSON payload in MongoDB / JSON lake
  - Generate tracking batch_id and payload_id
      │
      ▼
Stage 2: Standardization Engine
  - Canonicalize pollutant aliases (e.g. "PM 2.5" -> "pm25")
  - Chemical SATP molar mass unit conversion (ppb/ppm -> µg/m³)
  - Normalize timestamps to UTC and Local
      │
      ▼
Stage 3: Validation & QA Gatekeeper
  - Check physical plausibility ranges [min, max]
  - Detect stuck sensor / flatline states (>=6 invariant hours)
  - Synthesize missing interval records
  - Tag quality flags (VALID, OUT_OF_RANGE, MISSING_VALUE, STUCK_VALUE, etc.)
      │
      ▼
Stage 4: Spatiotemporal Weather Integration
  - Calculate station-to-weather Haversine distance
  - Filter candidates within max distance (15 km) and time delta (±30 min)
  - Enrich matched readings with temperature, humidity, wind, and pressure
  - Route rejected records to `unmatched_records` table with audit reasons
      │
      ▼
Stage 5: Aggregation & Exceedance Analytics
  - Hourly summary with pollutant min, max, mean, and completeness %
  - Daily summary enforcing 18/24h (>=75%) EPA completeness requirement
  - Compare valid daily means against Indian NAAQS and WHO 2021 standards
      │
      ▼
Stage 6: Idempotent Relational Persistence
  - Upsert to PostgreSQL / SQLite DW using ON CONFLICT clauses
  - Record audit metrics in `data_quality_reports` and `ingestion_logs`
```

---

### 2. CLI Execution Instructions

The pipeline can be executed directly from the terminal with various options:

```bash
# Run in default synthetic demo mode (calibrated Pune/PCMC dataset)
python scripts/run_pipeline.py

# Run with PySpark distributed transformation engine
python scripts/run_pipeline.py --spark

# Run for a specific date window
python scripts/run_pipeline.py --start-date 2026-10-01 --end-date 2026-11-15

# Run for a subset of stations
python scripts/run_pipeline.py --stations PUNE-SHIV PCMC-BHOS

# Attempt live API ingestion from OpenAQ and Open-Meteo
python scripts/run_pipeline.py --live
```

---

### 3. Automated Database Initialization

To create schema tables, B-tree indexes, and seed monitoring station metadata:

```bash
python scripts/initialize_db.py
```

---

### 4. Automated Testing Suite

To execute the complete 22-test automated test suite across all pipeline stages:

```bash
pytest
```
All unit tests execute in an isolated environment without requiring external network connectivity or active database servers.
