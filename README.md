# Air Quality Exposure Pattern Explorer
### Industry-Grade Data Engineering and Environmental Intelligence Application

[![Python 3.11+](https://img.shields.io/badge/python-3.11+-blue.svg)](https://www.python.org/downloads/)
[![Apache Spark](https://img.shields.io/badge/Apache%20Spark-3.5%2F4.3-E25A1C.svg)](https://spark.apache.org/)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-15-336791.svg)](https://www.postgresql.org/)
[![MongoDB](https://img.shields.io/badge/MongoDB-6.0-47A248.svg)](https://www.mongodb.com/)
[![Streamlit](https://img.shields.io/badge/Streamlit-1.40+-FF4B4B.svg)](https://streamlit.io/)
[![Plotly](https://img.shields.io/badge/Plotly-6.0%2F7.0-3F4F75.svg)](https://plotly.com/)
[![Tests](https://img.shields.io/badge/Tests-22%20Passed-success.svg)](https://pytest.org/)

---

## 1. Project Overview & Problem Statement

Urban air pollution is a leading environmental health risk responsible for millions of premature deaths globally. Municipalities deploy Continuous Ambient Air Quality Monitoring Stations (CAAQMS); however, raw sensor telemetry is plagued by:
- Heterogeneous naming conventions (`PM 2.5`, `pm25`, `PM2.5`) and inconsistent engineering units (`ppb`, `ppm`, `mg/m³`, `µg/m³`).
- Sensor malfunctions, zero-point baseline drift, and invariant stuck flatlines.
- Lack of spatiotemporal synchronization with atmospheric meteorology (temperature, relative humidity, wind velocity, and planetary boundary layer trapping).
- Misleading compliance evaluations where 1-hour spikes are erroneously compared directly against 24-hour statutory standards, or invalid daily averages are computed from incomplete observation windows.

The **Air Quality Exposure Pattern Explorer** solves these challenges by providing an end-to-end data engineering architecture, rigorous QA validation gates, spatiotemporal weather fusion, automated 18/24h regulatory completeness enforcement, separate regulatory (NAAQS) and health (WHO) exceedance tracking, and an interactive environmental intelligence dashboard.

Focus Area: **Pune and Pimpri-Chinchwad Metropolitan Region (Maharashtra, India)** with six representative monitoring stations (Shivajinagar, Bhosari MIDC, Pashan IITM, Nigdi Pradhikaran, Katraj Zoo Basin, and Lohegaon Airport).

---

## 2. Key Features

- **Automated Multi-Stage ETL Pipeline**: Modular 6-stage architecture covering Ingestion, Standardization, Quality Validation, Spatiotemporal Weather Integration, Aggregation, and Idempotent Relational Persistence.
- **Enterprise Dual-Engine Storage Tier**:
  - *Production*: PostgreSQL Data Warehouse + MongoDB Raw Payload Lake.
  - *Self-Healing Fallback*: File-backed SQLite DW + File-backed JSON Lake for 100% functionality out of the box in isolated demo environments.
- **Scientific Stoichiometric Unit Normalization**: Converts gaseous pollutants (`NO2`, `SO2`, `CO`, `O3`) from `ppb`/`ppm` to canonical `µg/m³` (or `mg/m³` for `CO`) using chemical molar masses at SATP standard conditions (25°C, 101.325 kPa, $V_m = 24.454 \text{ L/mol}$).
- **Non-Destructive Quality Validation**: Classifies readings into `VALID`, `OUT_OF_RANGE`, `MISSING_VALUE`, `DUPLICATE`, `INVALID_TIMESTAMP`, `MISSING_INTERVAL`, and `STUCK_VALUE` (invariant readings $\ge 6$ consecutive hours) without dropping raw audit trails.
- **Spatiotemporal Weather Integration**: Haversine geospatial matching ($\le 15\text{ km}$) and temporal synchronization ($\le \pm 30\text{ min}$) separating valid pairs from unmatched records with explicit audit reasons.
- **Strict 18/24-Hour Completeness Gate**: Enforces US EPA and Indian CPCB NAAQS guidelines requiring at least 18 valid hourly observations ($\ge 75\%$) before computing official 24-hour daily averages.
- **Dual Exceedance Monitoring**: Separates Indian NAAQS statutory limits (PM2.5: 60 µg/m³, PM10: 100 µg/m³) from WHO 2021 evidence-based health targets (PM2.5: 15 µg/m³, PM10: 45 µg/m³).
- **Interactive Streamlit Intelligence Dashboard**: 6 dedicated analysis pages with responsive Plotly visualizations, KPI summary cards, diurnal curves, weather correlation matrices, wind roses, and CSV export.
- **PySpark Distributed Batch Engine**: Scalable distributed transformations and window aggregations using PySpark DataFrames.

---

## 3. Technology Stack

| Layer | Technologies |
| :--- | :--- |
| **Backend & Pipeline** | Python 3.11+, PySpark, Pandas, NumPy, Requests, PyYAML, python-dotenv, holidays |
| **Relational DW** | PostgreSQL 15+ (Production) / SQLite3 (Fallback / Zero-Dependency Mode) via SQLAlchemy & psycopg2 |
| **Raw Data Lake** | MongoDB 6.0+ (Production) / Structured JSON Object Lake (Fallback) via PyMongo |
| **Frontend UI** | Streamlit, Plotly Express, Plotly Graph Objects |
| **Testing & QA** | Pytest, In-Memory Temp DB Fixtures |
| **Containerization** | Docker, Docker Compose |

---

## 4. System Architecture

```
       [OpenAQ API]         [Open-Meteo Weather API]
             │                          │
             ▼                          ▼
     ┌──────────────────────────────────────────────┐
     │  Stage 1: Ingestion & Raw Lake Storage       │
     │  - Rate Limiting, Retries, Exponential Backoff│
     │  - Raw JSON Lake (MongoDB / Document Store)  │
     └──────────────────────┬───────────────────────┘
                            ▼
     ┌──────────────────────────────────────────────┐
     │  Stage 2: Standardization Engine             │
     │  - Pollutant Aliasing & UTC Timestamp Normalization
     │  - SATP Chemical Molar-Mass Unit Conversions │
     └──────────────────────┬───────────────────────┘
                            ▼
     ┌──────────────────────────────────────────────┐
     │  Stage 3: Validation & QA Gatekeeper         │
     │  - Physical Plausibility Limits              │
     │  - Negative Values & Outlier Spikes          │
     │  - Stuck Sensor / Flatline Detection         │
     │  - Missing Interval Synthesis                │
     └──────────────────────┬───────────────────────┘
                            ▼
     ┌──────────────────────────────────────────────┐
     │  Stage 4: Spatiotemporal Weather Integration │
     │  - Haversine Geospatial Proximity (<= 15 km) │
     │  - Temporal Synchronization (<= ±30 min)     │
     │  - Separation of Matched vs Unmatched Records│
     └──────────────────────┬───────────────────────┘
                            ▼
     ┌──────────────────────────────────────────────┐
     │  Stage 5: Aggregation & Exceedance Analytics │
     │  - PySpark Distributed Window Aggregations   │
     │  - EPA 18/24h Completeness Rule Enforcement  │
     │  - NAAQS (Regulatory) vs WHO 2021 (Health)   │
     └──────────────────────┬───────────────────────┘
                            ▼
     ┌──────────────────────────────────────────────┐
     │  Stage 6: Idempotent DW Persistence          │
     │  - Relational Schema (PostgreSQL / SQLite)   │
     │  - Ingestion Logs & DQ Audit Reports         │
     └──────────────────────┬───────────────────────┘
                            ▼
     ┌──────────────────────────────────────────────┐
     │  Streamlit Multi-Page Interactive Dashboard  │
     │  - Plotly Publication-Grade Visualizations   │
     │  - Executive KPIs, Wind Rose, Exceedances    │
     │  - Interactive Filtering, Data Explorer, CSV │
     └──────────────────────────────────────────────┘
```

---

## 5. Project Directory Structure

```
air-quality-explorer/
├── app.py                      # Main Streamlit Dashboard application
├── requirements.txt            # Python dependencies
├── .env.example                # Template for environment variables
├── .env                        # Local environment credentials
├── .gitignore                  # Git ignore rules
├── README.md                   # Comprehensive project documentation
├── Dockerfile                  # Container build instructions
├── docker-compose.yml          # Multi-container orchestration (Postgres, Mongo, App)
├── pytest.ini                  # Pytest configuration
│
├── config/
│   ├── thresholds.yaml         # Complete configurable thresholds & station registry
│   ├── pollutant_standards.yaml# NAAQS & WHO 2021 exposure guidelines
│   └── data_quality_rules.yaml # Plausibility limits & stuck sensor rules
│
├── data/
│   ├── stations.csv            # Monitoring stations metadata (Pune & PCMC)
│   ├── sample_air_quality.csv  # Calibrated 45-day air quality sample observations
│   ├── sample_weather.csv      # Synchronized 45-day hourly weather observations
│   └── air_quality_dw.db       # Relational Data Warehouse (auto-initialized)
│
├── src/
│   ├── __init__.py
│   ├── db.py                   # Dual-engine DB manager (PG / SQLite + Mongo / JSON)
│   ├── ingest.py               # OpenAQ & Open-Meteo API ingestion engine
│   ├── standardize.py          # Unit conversion & canonical aliasing
│   ├── validate.py             # Quality checks, flatlines, missing intervals
│   ├── join_weather.py         # Haversine spatiotemporal matching
│   ├── aggregate.py            # Hourly/daily summaries & 18/24h rule
│   ├── pipeline.py             # End-to-end orchestrator
│   ├── analytics.py            # Diurnal profiling, wind rose, correlations
│   └── utils.py                # Logging, distance, calendar & holiday enrichment
│
├── sql/
│   └── schema.sql              # Normalized DDL schema & B-tree indexes
│
├── tests/
│   ├── test_standardize.py     # Unit tests for aliasing & unit conversion
│   ├── test_validate.py        # Unit tests for ranges, flatlines, missing data
│   ├── test_weather_join.py    # Unit tests for distance & time matching limits
│   ├── test_aggregate.py       # Unit tests for 18h completeness & exceedances
│   └── test_database.py        # Unit tests for idempotent schema operations
│
├── docs/
│   ├── architecture.md         # Detailed architectural documentation
│   ├── data_dictionary.md      # Schema tables & column data dictionary
│   ├── sources_and_limitations.md # Atmospheric methodology & scientific advisory
│   └── pipeline_documentation.md  # Pipeline execution manual
│
└── scripts/
    ├── initialize_db.py        # Database schema migration & station seeding
    ├── generate_sample_data.py # Calibrated Pune/PCMC synthetic telemetry generator
    └── run_pipeline.py         # CLI pipeline runner
```

---

## 6. Installation & Quick Start

### Prerequisites
- Python 3.11+
- Git
- (Optional for full containerization) Docker & Docker Compose

### Step 1: Clone Repository & Create Environment
```bash
git clone https://github.com/your-username/air-quality-explorer.git
cd air-quality-explorer
python -m venv venv
# On Windows:
.\venv\Scripts\activate
# On Linux/macOS:
source venv/bin/activate
```

### Step 2: Install Dependencies
```bash
pip install -r requirements.txt
```

### Step 3: Configure Environment
Copy `.env.example` to `.env`:
```bash
cp .env.example .env
```
*(By default, if PostgreSQL and MongoDB are not running on localhost, the application automatically uses the high-performance local SQLite database and JSON raw lake).*

### Step 4: Initialize Database & Generate Datasets
```bash
python scripts/initialize_db.py
python scripts/generate_sample_data.py
```

### Step 5: Execute Data Pipeline
```bash
python scripts/run_pipeline.py
```

### Step 6: Launch Streamlit Dashboard
```bash
streamlit run app.py
```
Open your browser at `http://localhost:8501`.

---

## 7. Running Automated Tests

Run the complete 22-test automated test suite:
```bash
pytest
```
Expected output:
```
tests/test_aggregate.py ....                                             [ 18%]
tests/test_database.py ...                                               [ 31%]
tests/test_standardize.py ......                                         [ 59%]
tests/test_validate.py ......                                            [ 86%]
tests/test_weather_join.py ...                                           [100%]
======================= 22 passed in 11.45s =======================
```

---

## 8. Docker Deployment

To launch the complete multi-service stack (PostgreSQL + Timescale/PG + MongoDB + Streamlit App) using Docker Compose:

```bash
docker-compose up --build -d
```
Services initialized:
- PostgreSQL Data Warehouse: `localhost:5432`
- MongoDB Raw Payload Lake: `localhost:27017`
- Streamlit Web Dashboard: `http://localhost:8501`

To view logs:
```bash
docker-compose logs -f app
```
To tear down:
```bash
docker-compose down -v
```

---

## 9. Dashboard Pages Overview

1. **Executive Overview**: Network status KPIs (Avg PM2.5, Avg PM10, Active Stations, Total Observations, NAAQS Exceedances, Data Completeness), daily pollution trend charts with threshold reference lines, station pollution ranking, and geospatial network map.
2. **Station Comparison**: Diurnal curves by hour of day (0-23), weekday vs. weekend emission shifts, and statistical box plots with outlier distributions.
3. **Time-Series Explorer**: High-resolution synchronized time-series with dual-axis overlay (e.g. PM2.5 vs. Wind Speed or Ambient Temperature), highlighted quality flags, and interactive observation inspection table.
4. **Exceedance Monitoring**: Indian NAAQS 24h statutory breaches versus WHO 2021 health targets, station severity breakdown (`MODERATE`, `HIGH`, `SEVERE`, `HAZARDOUS`), and direct CSV export.
5. **Data Quality & Audit**: Audit gatekeeper reporting total records, valid records %, out-of-range counts, missing intervals, stuck sensor flatlines, and weather matching success rates with unmatched rejection logs.
6. **Data Explorer**: Live SQL table viewer for all seven DW tables with search, sorting, filtering, and instant CSV download.
7. **Pipeline Management**: On-demand manual batch trigger with option to toggle between sample demonstration data and live OpenAQ / Open-Meteo REST APIs, plus execution audit logs.

---

## 10. Scientific Advisory

> **CRITICAL SCIENTIFIC PRINCIPLE:**
> Statistical correlation between surface meteorological conditions (such as low wind speed or temperature) and elevated pollutant concentrations **does not establish direct causation**. Atmospheric dispersion involves non-linear turbulence, boundary-layer dynamics, planetary inversion heights, and complex photochemical kinetics (such as VOC-NOx-Ozone radical cycles). While calm winds correlate with stagnant particulate matter, the primary physical driver is lack of advective dispersion paired with active local emission sources.

---

## 11. License & Citation
Developed for real-world environmental analytics, continuous air quality monitoring, and exposure pattern intelligence. Distributed under the MIT License.
