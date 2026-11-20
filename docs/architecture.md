# System Architecture Documentation
## Air Quality Exposure Pattern Explorer

### 1. Architectural Overview

The **Air Quality Exposure Pattern Explorer** is an industry-grade, multi-tiered environmental intelligence platform designed to ingest, normalize, validate, analyze, and visualize high-frequency atmospheric and meteorological telemetry across municipal monitoring networks.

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

### 2. Dual-Engine Persistence Tier

The platform implements an **Enterprise Dual-Engine Persistence Architecture**:

1. **Production Cluster Mode**:
   - **Raw Data Lake**: MongoDB (`raw_air_quality`, `raw_weather`, `ingestion_logs` collections) stores immutable, unparsed payloads with source headers, response status codes, and arrival timestamps.
   - **Relational Data Warehouse**: PostgreSQL with relational integrity, primary keys, foreign keys, unique constraints, and B-tree indexes.

2. **Self-Healing Fallback / Demonstration Mode**:
   - Automatically detects whether PostgreSQL (port 5432) or MongoDB (port 27017) are actively reachable.
   - If services are offline, the engine transparently redirects to file-backed SQLite (`data/air_quality_dw.db`) and file-backed JSON store (`data/raw_store/`) without code changes, crashes, or data loss.

---

### 3. Pipeline Stages & Data Flow

#### Stage 1: Ingestion
- Ingests measurements from OpenAQ REST API and Open-Meteo Archive/Forecast API.
- Replays calibrated historical telemetry in offline demonstration mode.
- Preserves raw payloads with UUID keys for auditability.

#### Stage 2: Standardization
- Resolves disparate naming conventions (e.g., `PM 2.5`, `pm25`, `PM2.5` -> `pm25`).
- Normalizes gas concentrations using chemical stoichiometry at Standard Ambient Temperature and Pressure (SATP: 25 °C, 101.325 kPa, molar volume $V_m = 24.454 \text{ L/mol}$):
  $$\text{Concentration } (\mu\text{g/m}^3) = \frac{\text{Concentration } (\text{ppb}) \times \text{Molar Mass } (g/\text{mol})}{24.454}$$

#### Stage 3: Validation & QA
- Applies strict physical plausibility bounds defined in YAML.
- Detects sensor drift and flatlines (stuck invariant readings $\ge 6$ consecutive hours).
- Enforces non-destructive flagging (`VALID`, `OUT_OF_RANGE`, `MISSING_VALUE`, `DUPLICATE`, `INVALID_TIMESTAMP`, `MISSING_INTERVAL`, `STUCK_VALUE`).

#### Stage 4: Spatiotemporal Weather Integration
- Computes great-circle distances via the Haversine formula:
  $$d = 2 R \arcsin\left(\sqrt{\sin^2\left(\frac{\Delta\phi}{2}\right) + \cos\phi_1\cos\phi_2\sin^2\left(\frac{\Delta\lambda}{2}\right)}\right)$$
- Rejects observations where distance exceeds $15\text{ km}$ or temporal offset exceeds $\pm 30\text{ minutes}$, storing rejects in `unmatched_records` with human-readable diagnostic reasons.

#### Stage 5: Aggregation & Exceedance Processing
- **Hourly Summary**: Computes valid means, minimums, maximums, and valid observation counts.
- **Daily Summary & 18/24h Completeness Gate**: Under US EPA and Indian NAAQS regulatory guidelines, daily averages are strictly flagged as invalid if fewer than 18 valid hourly observations ($\ge 75\%$) are recorded in a 24-hour cycle.
- **Exceedance Monitoring**: Compares daily averages against Indian NAAQS (PM2.5 = 60 µg/m³, PM10 = 100 µg/m³) and WHO 2021 Global Guidelines (PM2.5 = 15 µg/m³, PM10 = 45 µg/m³), strictly distinguishing regulatory standards from public health guidance.
