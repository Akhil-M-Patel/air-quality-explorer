# System Architecture Documentation
## Air Quality Exposure Pattern Explorer

### 1. Architectural Overview

The **Air Quality Exposure Pattern Explorer** is an industry-grade, multi-tiered environmental data engineering and analytics platform designed to ingest, normalize, validate, analyze, and visualize high-frequency atmospheric and meteorological telemetry across municipal monitoring networks.

```
       [OpenAQ REST API]         [Open-Meteo Weather API]
              │                              │
              ▼                              ▼
      ┌──────────────────────────────────────────────────┐
      │  Stage 1: Ingestion & Raw Lake Storage           │
      │  - Rate Limiting, Retries, Exponential Backoff   │
      │  - Raw JSON Lake: MongoDB Document Store         │
      └──────────────────────┬───────────────────────────┘
                             ▼
      ┌──────────────────────────────────────────────────┐
      │  Stage 2: Standardization Engine                 │
      │  - Pollutant Aliasing & UTC Timestamp ISO-8601   │
      │  - SATP Chemical Molar-Mass Unit Conversions     │
      └──────────────────────┬───────────────────────────┘
                             ▼
      ┌──────────────────────────────────────────────────┐
      │  Stage 3: Validation & QA Gatekeeper             │
      │  - Physical Plausibility Range Verification      │
      │  - Negative Values & Outlier Spike Detection     │
      │  - Stuck Sensor / Flatline Detection (>= 6h)     │
      │  - Missing Interval Synthesis & Audit Flagging   │
      └──────────────────────┬───────────────────────────┘
                             ▼
      ┌──────────────────────────────────────────────────┐
      │  Stage 4: Spatiotemporal Weather Integration     │
      │  - Haversine Geospatial Proximity (<= 15 km)     │
      │  - Temporal Synchronization (<= ±30 min)         │
      │  - Separation of Matched vs Unmatched Records    │
      └──────────────────────┬───────────────────────────┘
                             ▼
      ┌──────────────────────────────────────────────────┐
      │  Stage 5: Aggregation & Exceedance Analytics     │
      │  - PySpark Distributed Window Aggregations       │
      │  - EPA 18/24h (>= 75%) Completeness Enforcement  │
      │  - CPCB NAAQS (Regulatory) vs WHO 2021 (Health)  │
      └──────────────────────┬───────────────────────────┘
                             ▼
      ┌──────────────────────────────────────────────────┐
      │  Stage 6: Idempotent DW Persistence              │
      │  - Relational Schema: PostgreSQL Data Warehouse  │
      │  - Ingestion Logs & DQ Audit Reports             │
      └──────────────────────┬───────────────────────────┘
                             ▼
      ┌──────────────────────────────────────────────────┐
      │  Streamlit Multi-Page Interactive Dashboard      │
      │  - Plotly Publication-Grade Dark Visualizations  │
      │  - 5 Real-Time KPI Cards (Live SQL Queries)      │
      │  - Diurnal Profiles, Exceedances, Wind Rose      │
      │  - Transparent Empty States & Connection Status  │
      └──────────────────────────────────────────────────┘
```

---

### 2. Tiered Persistence Architecture

The platform implements a decoupled, polyglot persistence architecture separating raw semi-structured ingestion from structured analytical querying:

1. **Raw Ingestion Layer (MongoDB Data Lake)**:
   - Stores raw, unparsed API payloads directly as received from OpenAQ and Open-Meteo.
   - Collections: `raw_measurements`, `raw_weather`, `raw_stations`, `ingestion_audit_logs`.
   - Preserves complete payload provenance, HTTP response headers, ingestion timestamps, and unique batch UUIDs.
   - Allows schema evolution without breaking downstream relational constraints.

2. **Analytical Layer (PostgreSQL Data Warehouse)**:
   - Houses cleaned, validated, standardized, and aggregated relational tables.
   - Tables: `stations`, `validated_readings`, `weather_observations`, `hourly_summary`, `daily_summary`, `exceedances`, `unmatched_records`, `data_quality_reports`, `ingestion_logs`.
   - Enforces referential integrity (foreign keys), composite unique constraints (`ON CONFLICT` upserts for idempotence), and B-tree indexes for analytical query acceleration.
   - Strictly requires active PostgreSQL service (no fallback to SQLite).

---

### 3. Pipeline Stages & Engineering Design

#### Stage 1: Data Ingestion (`src/ingest.py`)
- Interfaces with the OpenAQ v2 REST API (`/v2/measurements`) and Open-Meteo Historical Archive API.
- Implements resilient HTTP client patterns: exponential backoff retries, connection timeouts, and pagination handling.
- Stores immutable JSON documents into MongoDB with audit metadata (`batch_id`, `source_payload_id`, `ingested_at`).

#### Stage 2: Data Standardization (`src/standardize.py`)
- Resolves disparate naming conventions (e.g., `PM 2.5`, `pm25`, `PM2.5` -> `pm25`).
- Normalizes gas concentrations using chemical stoichiometry at Standard Ambient Temperature and Pressure (SATP: 25 °C, 101.325 kPa, molar volume $V_m = 24.454 \text{ L/mol}$):
  $$\text{Concentration } (\mu\text{g/m}^3) = \frac{\text{Concentration } (\text{ppb}) \times \text{Molar Mass } (g/\text{mol})}{24.454}$$
- Normalizes timestamps to ISO-8601 UTC and derives localized timestamps.

#### Stage 3: Validation & QA Gatekeeper (`src/validate.py`)
- Evaluates readings against configurable physical plausibility limits defined in `config/pipeline_config.yaml`.
- Flags negative readings, impossible spikes, and future-dated timestamps.
- **Sensor Drift & Stuck Sensor Detection**: Flags sensors reporting identical numerical values for 6 or more consecutive hours.
- **Non-Destructive Tagging**: Rather than silently discarding invalid data, records are preserved with audit tags:
  `VALID`, `OUT_OF_RANGE`, `MISSING_VALUE`, `DUPLICATE`, `INVALID_TIMESTAMP`, `MISSING_INTERVAL`, `STUCK_VALUE`.

#### Stage 4: Spatiotemporal Weather Integration (`src/join_weather.py`)
- Calculates great-circle spatial distances via the Haversine formula:
  $$d = 2 R \arcsin\left(\sqrt{\sin^2\left(\frac{\Delta\phi}{2}\right) + \cos\phi_1\cos\phi_2\sin^2\left(\frac{\Delta\lambda}{2}\right)}\right)$$
- Enforces strict spatiotemporal joining limits:
  - Geospatial proximity $\le 15\text{ km}$.
  - Temporal synchronization $\le \pm 30\text{ minutes}$.
- Records violating spatiotemporal constraints are preserved in `unmatched_records` with detailed audit rejection reasons.

#### Stage 5: Aggregation & Exceedance Processing (`src/aggregate.py`)
- **Hourly Summary**: Computes hourly valid means, minimums, maximums, and completeness percentage per station.
- **Daily Summary & 18/24h Completeness Gate**: Under US EPA and CPCB regulatory guidelines, a daily average is valid **only** if at least 18 hourly observations ($\ge 75\%$) are valid. Days with $< 18$ valid hours are flagged `is_valid_day = False` to prevent biased regulatory metrics.
- **Exceedance Monitoring**: Compares valid daily averages against:
  - **Indian NAAQS (CPCB)**: PM2.5 = 60 µg/m³, PM10 = 100 µg/m³ (24-hour national regulatory standard).
  - **WHO 2021 Global Air Quality Guidelines**: PM2.5 = 15 µg/m³, PM10 = 45 µg/m³ (international health advisory guidance).
  - Categorizes severity into `MODERATE`, `HIGH`, `SEVERE`, `HAZARDOUS`.

#### Stage 6: Database Persistence (`src/db.py`)
- Executes atomic, idempotent PostgreSQL upserts (`INSERT ... ON CONFLICT DO UPDATE`).
- Maintains automated audit trails in `ingestion_logs` and `data_quality_reports`.
