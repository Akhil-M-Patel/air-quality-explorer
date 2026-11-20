# Air Quality Exposure Pattern Explorer
### Industry-Grade Data Engineering and Environmental Intelligence Application
**TY B.Tech Computer Science & Engineering (Artificial Intelligence & Analytics) Final Project**

[![Python 3.11+](https://img.shields.io/badge/python-3.11+-blue.svg)](https://www.python.org/downloads/)
[![Apache Spark](https://img.shields.io/badge/Apache%20Spark-3.5%2F4.3-E25A1C.svg)](https://spark.apache.org/)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-15-336791.svg)](https://www.postgresql.org/)
[![MongoDB](https://img.shields.io/badge/MongoDB-6.0-47A248.svg)](https://www.mongodb.com/)
[![Streamlit](https://img.shields.io/badge/Streamlit-1.40+-FF4B4B.svg)](https://streamlit.io/)
[![Plotly](https://img.shields.io/badge/Plotly-6.0%2F7.0-3F4F75.svg)](https://plotly.com/)
[![Tests](https://img.shields.io/badge/Tests-22%20Passed-success.svg)](https://pytest.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)

---

## 1. Project Overview & Problem Statement

Urban air pollution represents one of the most critical public health challenges of the 21st century. While government environmental agencies deploy Continuous Ambient Air Quality Monitoring Stations (CAAQMS) across urban corridors, raw sensor telemetry suffers from severe operational issues:
- **Disparate Data Contracts**: Heterogeneous naming conventions (`PM 2.5`, `pm25`, `PM2.5`) and inconsistent engineering units (`ppb`, `ppm`, `mg/m³`, `µg/m³`).
- **Sensor Telemetry Anomalies**: Uncalibrated zero-point drift, electrical noise spikes, negative readings, and invariant flatlines (stuck sensors).
- **Spatiotemporal Disconnect from Meteorology**: Air quality measurements collected without co-located atmospheric weather telemetry (ambient temperature, relative humidity, wind velocity, and barometric pressure).
- **Methodological Flaws in Compliance Reporting**: Erroneous direct comparison of 1-hour sensor spikes against 24-hour statutory standards, or computing 24-hour daily averages from insufficient or gappy observation windows.

The **Air Quality Exposure Pattern Explorer** is an end-to-end data engineering and analytics solution designed to ingest real atmospheric measurements, apply rigorous data quality validation gates, integrate synchronized meteorological observations, enforce statutory completeness criteria, and compute exposure patterns across municipal monitoring networks.

**Geographic Focus Area**: **Pune and Pimpri-Chinchwad Metropolitan Region (Maharashtra, India)** featuring six key monitoring stations:
1. `PUNE-SHIV`: Shivajinagar Station (Urban Commercial / High Traffic)
2. `PCMC-BHOS`: Bhosari MIDC Station (Heavy Industrial Corridor)
3. `PUNE-PASH`: Pashan IITM Observatory (Institutional Green Belt)
4. `PCMC-NIGD`: Nigdi Pradhikaran Station (Suburban Residential)
5. `PUNE-KATR`: Katraj Zoo Basin Station (Suburban Mixed Basin)
6. `PUNE-LOHE`: Lohegaon Airport Station (Aviation Mixed Urban)

---

## 2. Key Architecture & Features

- **Decoupled Polyglot Persistence Architecture**:
  - **Raw Data Lake (MongoDB)**: Ingests and preserves immutable, unparsed API JSON payloads directly from OpenAQ and Open-Meteo, preserving full audit provenance.
  - **Analytical Data Warehouse (PostgreSQL)**: Fully normalized relational star schema enforcing primary keys, foreign key constraints, composite unique keys (`ON CONFLICT` idempotent upserts), and optimized B-tree indexes.
  - *Strict Production Stack*: SQLite has been completely purged; all operational querying is routed through PostgreSQL and MongoDB.
- **Authentic External API Ingestion**:
  - Interfaces directly with the **OpenAQ v2 REST API** (`/v2/measurements`) for criteria pollutants (`PM2.5`, `PM10`, `NO2`, `SO2`, `CO`, `O3`).
  - Synchronizes surface meteorological parameters from the **Open-Meteo Historical Weather Archive & Forecast API**.
  - Implements resilient HTTP client patterns: exponential backoff retries, connection timeouts, and pagination handling.
- **Scientific Stoichiometric Standardization Engine**:
  - Canonicalizes pollutant aliases and normalizes timestamps to ISO-8601 UTC with localized timestamps (IST, UTC+5:30).
  - Converts gaseous pollutants from volumetric ratios (`ppb`/`ppm`) to canonical mass concentrations (`µg/m³`, `CO` in `mg/m³`) using chemical molar masses at Standard Ambient Temperature and Pressure (SATP: 25 °C, 101.325 kPa, $V_m = 24.454 \text{ L/mol}$):
    $$\text{Concentration } (\mu\text{g/m}^3) = \frac{\text{Concentration } (\text{ppb}) \times \text{Molar Mass } (g/\text{mol})}{24.454}$$
- **Non-Destructive Data Quality Gatekeeper**:
  - Flags readings into `VALID`, `OUT_OF_RANGE`, `MISSING_VALUE`, `DUPLICATE`, `INVALID_TIMESTAMP`, `MISSING_INTERVAL`, and `STUCK_VALUE` (invariant readings $\ge 6$ consecutive hours) without dropping raw audit trails.
- **Spatiotemporal Weather Fusion**:
  - Haversine geospatial proximity ($\le 15\text{ km}$) and temporal synchronization ($\le \pm 30\text{ min}$).
  - Automatically isolates non-matching observations into `unmatched_records` with detailed audit reasons.
- **Strict 18/24-Hour Completeness Gate**:
  - Enforces US EPA and Indian CPCB NAAQS regulatory guidelines requiring at least 18 valid hourly observations ($\ge 75\%$) before computing an official 24-hour daily average.
- **Multi-Standard Exceedance Benchmarking**:
  - Strictly distinguishes statutory Indian NAAQS limits (PM2.5: 60 µg/m³, PM10: 100 µg/m³) from WHO 2021 Global Air Quality Guidelines (PM2.5: 15 µg/m³, PM10: 45 µg/m³).
- **Dark Environmental Monitoring Dashboard**:
  - Executive Overview features **exactly 5 evenly distributed KPI cards** powered by live SQL queries (Average PM2.5, Average PM10, Active Stations, Total Observations, NAAQS Exceedances).
  - Deep emerald green branding (`#10B981`), dark slate surfaces (`#0B0F19`, `#1E293B`), responsive Plotly dark theme, and transparent empty states with live DB connection pills.
- **PySpark Distributed Batch Engine**:
  - Supports distributed transformations and window aggregations for large-scale telemetry workloads.

---

## 3. Technology Stack

| Layer | Technologies | Justification / Role |
| :--- | :--- | :--- |
| **Backend & Pipeline** | Python 3.11+, PySpark 3.5/4.3, Pandas, NumPy, Requests, PyYAML, python-dotenv, holidays | High-performance ETL, distributed aggregations, and calendar enrichment |
| **Analytical DW** | PostgreSQL 13+ via SQLAlchemy & psycopg2 | Acid-compliant, relational data warehouse with B-tree indexes and constraints |
| **Raw Data Lake** | MongoDB 6.0+ via PyMongo | Schema-agnostic JSON document lake for raw API payloads and provenance |
| **Frontend UI** | Streamlit | Interactive, reactive multi-page web application |
| **Visualizations** | Plotly Express & Graph Objects | Publication-grade, dark-themed responsive interactive charts |
| **Testing & QA** | Pytest (22 automated test cases) | Automated regression testing of all pipeline transformation and QA stages |
| **Containerization** | Docker, Docker Compose | Reproducible multi-service deployment |

---

## 4. System Architecture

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

## 5. Project Directory Structure

```
DEVL Mini Project/
├── app.py                      # Main Streamlit Dashboard (7 navigation pages, dark theme)
├── requirements.txt            # Python dependencies
├── .env.example                # Template for environment credentials
├── .env                        # Local database & API configuration
├── .gitignore                  # Git ignore rules
├── README.md                   # Comprehensive project documentation & Viva Guide
├── Dockerfile                  # Application containerization definition
├── docker-compose.yml          # Multi-container orchestration (PostgreSQL, MongoDB, App)
├── pytest.ini                  # Pytest test execution configuration
│
├── config/
│   ├── pipeline_config.yaml    # Master pipeline config, thresholds, and station registry
│   ├── pollutant_standards.yaml# CPCB NAAQS & WHO 2021 exposure thresholds
│   └── data_quality_rules.yaml # Plausibility limits & stuck sensor rules
│
├── data/
│   └── stations.csv            # Monitoring stations metadata (Pune & PCMC CAAQMS)
│
├── src/
│   ├── __init__.py
│   ├── db.py                   # Polyglot DB manager (PostgreSQL DW + MongoDB Lake)
│   ├── ingest.py               # OpenAQ & Open-Meteo live API ingestion engine
│   ├── standardize.py          # SATP unit conversion & canonical aliasing
│   ├── validate.py             # Quality checks, flatlines, missing intervals
│   ├── join_weather.py         # Haversine spatiotemporal matching
│   ├── aggregate.py            # Hourly/daily summaries & 18/24h completeness rule
│   ├── pipeline.py             # End-to-end pipeline orchestrator
│   ├── analytics.py            # Diurnal curves, wind rose, correlation matrices
│   └── utils.py                # Logging, distance, calendar & holiday enrichment
│
├── sql/
│   └── schema.sql              # Normalized PostgreSQL DDL schema & B-tree indexes
│
├── tests/
│   ├── test_standardize.py     # Unit tests for aliasing & unit conversion
│   ├── test_validate.py        # Unit tests for ranges, flatlines, missing intervals
│   ├── test_weather_join.py    # Unit tests for distance & time matching limits
│   ├── test_aggregate.py       # Unit tests for 18h completeness & exceedances
│   └── test_database.py        # Unit tests for PostgreSQL schema and query handling
│
├── docs/
│   ├── architecture.md         # Detailed architectural documentation
│   ├── data_dictionary.md      # Schema tables & column data dictionary
│   ├── sources_and_limitations.md # Atmospheric methodology & scientific advisory
│   └── pipeline_documentation.md  # Pipeline execution manual
│
└── scripts/
    ├── initialize_db.py        # PostgreSQL schema migration & station seeding
    └── run_pipeline.py         # CLI pipeline runner
```

---

## 6. Installation & Quick Start

### Prerequisites
- Python 3.11+
- PostgreSQL 13+ (running locally on port `5432` or via Docker)
- MongoDB 6.0+ (running locally on port `27017` or via Docker)

### Step 1: Clone Repository & Create Environment
```bash
git clone https://github.com/your-username/DEVL-Mini-Project.git
cd "DEVL Mini Project"

python -m venv venv
# On Windows (PowerShell):
.\venv\Scripts\Activate.ps1
# On Linux / macOS:
source venv/bin/activate
```

### Step 2: Install Dependencies
```bash
pip install -r requirements.txt
```

### Step 3: Configure Environment
Copy `.env.example` to `.env` and verify database credentials:
```bash
cp .env.example .env
```
Ensure your `.env` contains:
```ini
POSTGRES_HOST=localhost
POSTGRES_PORT=5432
POSTGRES_DB=air_quality_dw
POSTGRES_USER=postgres
POSTGRES_PASSWORD=your_password
POSTGRES_SCHEMA=public

MONGO_URI=mongodb://localhost:27017
MONGO_DB=air_quality_lake
```

### Step 4: Initialize PostgreSQL Schema & Station Registry
Execute the database initialization script to create tables, B-tree indexes, and seed Pune/PCMC station metadata:
```bash
python scripts/initialize_db.py
```

### Step 5: Execute Ingestion Pipeline
Fetch live observations from OpenAQ and Open-Meteo, validate, aggregate, and store in PostgreSQL:
```bash
# Standard pipeline execution for Pune region
python scripts/run_pipeline.py

# Optional: Run with PySpark distributed transformations
python scripts/run_pipeline.py --spark

# Optional: Run for specific date window
python scripts/run_pipeline.py --start-date 2026-10-01 --end-date 2026-11-15
```

### Step 6: Launch Streamlit Web Dashboard
```bash
streamlit run app.py
```
Open your browser at `http://localhost:8501`.

---

## 7. Running Automated Tests

The test suite validates data transformation accuracy, physical plausibility gates, 18-hour completeness criteria, and spatiotemporal matching rules without requiring live network access or running database servers:

```bash
pytest
```

Expected output:
```
============================= test session starts =============================
platform win32 -- Python 3.13.5, pytest-9.2.0, pluggy-1.7.0
rootdir: C:\Users\Asus\Desktop\DEVL Mini Project
configfile: pytest.ini
testpaths: tests
collected 22 items

tests/test_aggregate.py ....                                             [ 18%]
tests/test_database.py ...                                               [ 31%]
tests/test_standardize.py ......                                         [ 59%]
tests/test_validate.py ......                                            [ 86%]
tests/test_weather_join.py ...                                           [100%]

======================= 22 passed in 16.20s =======================
```

---

## 8. Docker Deployment

To launch the entire platform in isolated containers using Docker Compose:

```bash
docker-compose up --build -d
```
Services deployed:
- **PostgreSQL Data Warehouse**: Port `5432`
- **MongoDB Raw Data Lake**: Port `27017`
- **Streamlit Web Application**: `http://localhost:8501`

To inspect application logs:
```bash
docker-compose logs -f app
```
To stop and clean up containers:
```bash
docker-compose down -v
```

---

## 9. Dashboard Pages Overview

The application provides seven dedicated navigation views:

1. **Executive Overview**:
   - Exactly 5 evenly distributed KPI cards: **Average PM2.5**, **Average PM10**, **Active Stations**, **Total Observations**, **NAAQS Exceedances**.
   - 24-hour pollution timeline comparing station values against statutory CPCB NAAQS reference thresholds.
   - Comparative station pollution ranking and interactive station geospatial map.
2. **Station Comparison**:
   - Diurnal exposure profiles (0–23 hours) showing morning and evening traffic commute spikes.
   - Weekday vs. weekend emissions shift analysis.
   - Statistical distribution box plots with outlier detection.
3. **Time-Series Explorer**:
   - High-resolution temporal telemetry viewer with synchronized dual-axis weather overlay (e.g., PM2.5 vs. Wind Speed or Ambient Temperature).
   - Non-destructive quality flag inspection.
4. **Exceedance Monitoring**:
   - Multi-standard exceedance analysis comparing statutory Indian NAAQS 24h limits against WHO 2021 health guidelines.
   - Exceedance severity classification (`MODERATE`, `HIGH`, `SEVERE`, `HAZARDOUS`) with CSV export.
5. **Data Quality & Audit**:
   - Complete audit trail of pipeline runs: total records, valid records %, out-of-range counts, missing intervals, stuck sensor flatlines.
   - Spatiotemporal weather matching success rates with rejection reasons.
6. **Data Explorer**:
   - Interactive SQL table viewer across all relational tables with filtering, column selection, and CSV export.
7. **Pipeline Management**:
   - Trigger on-demand pipeline ingestion batches directly from the UI with real-time diagnostic logs.

---

## 10. TY B.Tech CSE (AI & Analytics) Viva & Evaluation Guide

This section is prepared specifically to help students explain the data engineering design choices, mathematical foundations, and regulatory standards during project reviews and external viva examinations.

### Q1: Why did you choose a Polyglot Persistence architecture (MongoDB + PostgreSQL) instead of a single database?
**Answer:**
In modern data engineering, the "one-size-fits-all" database approach is an anti-pattern. 
1. **Raw Ingestion (MongoDB Data Lake)**: External APIs like OpenAQ frequently update their response structures, add metadata fields, or provide nested attributes. Ingesting raw JSON into MongoDB preserves the original source payloads immutably with zero schema coupling, preventing data loss if an unexpected payload arrives.
2. **Analytical Layer (PostgreSQL Data Warehouse)**: Downstream analytics, dashboard KPI calculations, and regulatory audits require ACID compliance, foreign key referential integrity, and composite uniqueness constraints (to prevent duplicate records during incremental ingestion). PostgreSQL provides rich B-tree indexing and lightning-fast relational joins for analytical queries.

### Q2: How does PySpark fit into this project?
**Answer:**
While Pandas is ideal for in-memory operations on small lookup datasets, PySpark provides distributed, memory-efficient data processing for large telemetry streams:
- PySpark uses lazy execution, constructing an Optimized Logical Plan via the Catalyst Optimizer before execution.
- In `src/aggregate.py`, PySpark executes window aggregations (`partitionBy("station_id").orderBy("timestamp_utc")`) to compute rolling metrics and sliding completeness windows across millions of hourly observations.
- The pipeline architecture supports toggling between standard Pandas and distributed PySpark engines via the `--spark` CLI flag.

### Q3: What is the 18/24-Hour Completeness Gate and why is it legally essential?
**Answer:**
Under regulatory guidelines established by both the Central Pollution Control Board (CPCB) and the US EPA:
- A statutory 24-hour daily ambient air quality average cannot be computed simply from 2 or 3 random readings.
- Calculating an average from just 4 night-time hours would artificially underestimate pollution, while averaging only 3 peak traffic hours would exaggerate exposure.
- **The 18/24-hour rule** dictates that at least **75% of the hours (18 out of 24)** must have valid observations for that day's average to be statistically and legally valid.
- In our pipeline, days with $< 18$ valid hours are flagged `is_valid_day = False` and their statutory averages are set to `NULL`, preventing biased regulatory compliance reporting.

### Q4: Why distinguish Indian NAAQS from WHO 2021 Air Quality Guidelines?
**Answer:**
- **Indian NAAQS (CPCB)**: These are **statutory legal regulations** enacted under the Air (Prevention and Control of Pollution) Act. Industries, municipalities, and state pollution control boards are legally liable for exceeding these limits (e.g., 24-hour PM2.5 limit of $60\ \mu\text{g/m}^3$ and PM10 limit of $100\ \mu\text{g/m}^3$).
- **WHO 2021 Guidelines**: These are **evidence-based health advisory targets** (e.g., 24-hour PM2.5 limit of $15\ \mu\text{g/m}^3$ and PM10 limit of $45\ \mu\text{g/m}^3$) indicating the threshold above which epidemiological studies demonstrate significant cellular and cardiovascular damage.
- Our application presents both side by side, showing regulatory compliance while transparently exposing health risks to citizens.

### Q5: How is spatiotemporal weather matching performed?
**Answer:**
Air quality monitoring masts and meteorological stations are rarely at the exact same geographical coordinate. We perform a two-dimensional spatiotemporal join:
1. **Spatial Distance**: Computed using the **Haversine formula**, which calculates the great-circle distance over the Earth's spherical surface between station coordinates $(\phi_1, \lambda_1)$ and weather coordinates $(\phi_2, \lambda_2)$:
   $$d = 2 R \arcsin\left(\sqrt{\sin^2\left(\frac{\Delta\phi}{2}\right) + \cos\phi_1\cos\phi_2\sin^2\left(\frac{\Delta\lambda}{2}\right)}\right)$$
   A candidate weather station is accepted only if $d \le 15\text{ km}$.
2. **Temporal Synchronization**: The time difference between the air quality reading and meteorological reading must be $|\Delta t| \le 30\text{ minutes}$.
3. Observations that fail either condition are preserved in `unmatched_records` with an audit rejection reason rather than being silently dropped.

### Q6: Why use non-destructive data quality validation instead of dropping bad rows?
**Answer:**
In production data engineering, dropping invalid or corrupted rows during ingestion is a major anti-pattern because it destroys data provenance and makes auditing impossible.
Instead, we implement **non-destructive tagging**:
- Every observation is assigned a `quality_flag` (`VALID`, `OUT_OF_RANGE`, `MISSING_VALUE`, `DUPLICATE`, `INVALID_TIMESTAMP`, `STUCK_VALUE`).
- Downstream aggregations filter for `quality_flag = 'VALID'` to compute clean metrics, while the `Data Quality & Audit` dashboard visualizes the failure breakdown to help environmental engineers identify malfunctioning hardware.

### Q7: What is stuck sensor detection and how is it implemented?
**Answer:**
When an electrochemical or optical sensor suffers from an electrical fault, telemetry freeze, or communication lockup, it often outputs the exact same numerical floating-point value repeatedly for hours.
- Our validator tracks consecutive readings per station and pollutant.
- If a sensor reports identical non-zero values for **6 or more consecutive hours** ($\ge 6\text{ h}$ flatline), the pipeline flags these observations as `STUCK_VALUE` and notifies the audit log.

### Q8: Does correlation between low wind speed and high PM2.5 imply causation?
**Answer:**
No. Correlation does not imply causation. 
Low surface wind speed does not *create* particulate matter. The particulate matter is produced by combustion sources (vehicular diesel exhaust, industrial boilers, biomass burning). However, low wind speeds and shallow atmospheric boundary layers suppress advective ventilation and turbulent dispersion, trapping emitted particles near the ground. Understanding this distinction is fundamental in environmental data science.

---

## 11. Scientific Advisory & Regulatory Thresholds

| Pollutant | Indian NAAQS 24h Limit (Statutory) | WHO 2021 Guideline (Health Advisory) | Primary Health Risk |
| :--- | :--- | :--- | :--- |
| **PM2.5** | $60\ \mu\text{g/m}^3$ | $15\ \mu\text{g/m}^3$ | Alveolar penetration, cardiovascular disease, systemic inflammation |
| **PM10** | $100\ \mu\text{g/m}^3$ | $45\ \mu\text{g/m}^3$ | Upper respiratory irritation, asthma exacerbation |
| **NO2** | $80\ \mu\text{g/m}^3$ | $25\ \mu\text{g/m}^3$ | Bronchial hyper-reactivity, precursor to tropospheric ozone |
| **SO2** | $80\ \mu\text{g/m}^3$ | $40\ \mu\text{g/m}^3$ | Bronchoconstriction, formation of acidic sulfate aerosols |
| **CO** | $2.0\ \text{mg/m}^3$ (8h) | $4.0\ \text{mg/m}^3$ (24h) | Formation of carboxyhemoglobin, hypoxia |
| **O3** | $100\ \mu\text{g/m}^3$ (8h) | $100\ \mu\text{g/m}^3$ (8h peak) | Oxidative respiratory damage, reduction in FEV1 lung capacity |

---

## 12. License & Academic Attribution

This project is developed as part of the **TY B.Tech CSE (Artificial Intelligence & Analytics)** curriculum for the academic year 2025–2026. Distributed under the MIT License.
