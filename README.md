# Air Quality Exposure Pattern Explorer

A Python project that collects air-quality readings for Pune, cleans and checks
them, stores the results in databases, and shows them in a Streamlit dashboard.

## Project flow

```text
OpenAQ API -> requests -> JSON -> Pandas / NumPy -> ETL pipeline
-> MongoDB + PostgreSQL -> Streamlit dashboard
```

OpenAQ provides public air-quality observations. Python sends an HTTP request to
the OpenAQ API and receives a JSON response. `src/ingest.py` reads the useful
JSON fields into normal Python dictionaries. Pandas converts those dictionaries
into tables, which are cleaned and checked before they are saved.

Open-Meteo is also used for weather readings. Weather values are matched with
air-quality values by location and time.

## Folder structure

```text
.
├── app.py                  # Streamlit dashboard entry point
├── config/
│   └── pipeline_config.yaml # Thresholds, API settings, and rules
├── docs/                    # Architecture, data dictionary, and source notes
├── scripts/
│   ├── initialize_db.py     # Creates PostgreSQL tables
│   └── run_pipeline.py      # Runs the ETL pipeline from the command line
├── sql/
│   └── schema.sql           # PostgreSQL table definitions
├── src/
│   ├── ingest.py            # Extracts OpenAQ and Open-Meteo data
│   ├── openaq_api.py         # Sends OpenAQ requests and converts JSON responses
│   ├── standardize.py       # Cleans names, units, and timestamps
│   ├── validate.py          # Checks missing, duplicate, invalid, and stuck readings
│   ├── join_weather.py      # Matches air-quality and weather records
│   ├── aggregate.py         # Builds hourly, daily, and exceedance summaries
│   ├── pipeline.py          # Runs the ETL stages in order
│   ├── db.py                # PostgreSQL and MongoDB connections and queries
│   ├── dashboard_data.py    # Read-only PostgreSQL queries for the dashboard
│   ├── analytics.py         # Small dashboard analysis helpers
│   ├── auth.py              # Dashboard user and role helpers
│   └── utils.py             # Shared configuration, date, and distance helpers
└── tests/                   # Automated checks for the pipeline and dashboard rules
```

The project deliberately keeps the Python modules in one `src` folder. There
are only a few modules, and each filename states its main responsibility. This
is easier to explain than creating many small folders.

## ETL pipeline

1. **Extract** – `OpenAQClient.fetch_measurements()` in `src/openaq_api.py`
   calls OpenAQ with `requests`, handles missing API keys and API errors, and
   converts the JSON response to simple reading dictionaries.
   `IngestionEngine.fetch_openaq_measurements()` coordinates that result with
   raw-payload storage and the MongoDB fallback.
2. **Store raw data** – the original API payload is saved in MongoDB when the
   connection is available. This keeps an unchanged source record for auditing.
3. **Transform** – `Standardizer.standardize_dataframe()` uses Pandas to make
   pollutant names, units, station IDs, and timestamps consistent. NumPy is used
   where numeric values and vector calculations are needed.
4. **Validate** – `DataValidator.validate_dataframe()` flags missing values,
   duplicates, invalid timestamps, out-of-range values, gaps, and flatline
   sensors. Flagged data is retained for the audit trail.
5. **Join and aggregate** – `WeatherIntegrator.match_observations()` adds nearby
   weather observations. `AggregatorEngine` creates hourly and daily results and
   applies the 18-of-24-hour completeness rule.
6. **Load** – `DatabaseManager` saves cleaned readings, summaries, quality
   reports, and exceedances to PostgreSQL with idempotent upserts.
7. **Display** – `app.py` is the Streamlit frontend. Its cached loaders call
   `src/dashboard_data.py`; that module performs the read-only PostgreSQL
   queries and returns tables for KPIs, charts, quality reports, and pipeline
   status.

## Libraries and why they are used

| Library | Purpose |
| --- | --- |
| Streamlit | Builds the dashboard interface. |
| Pandas | Reads, cleans, joins, and aggregates tabular data. |
| NumPy | Supports numeric and vector calculations. |
| requests | Sends HTTP requests to OpenAQ and Open-Meteo. |
| PyMongo | Stores and reads raw JSON API payloads in MongoDB. |
| SQLAlchemy + psycopg2 | Connect to PostgreSQL and run parameterized SQL. |
| PyYAML | Reads the project configuration file. |
| python-dotenv | Loads private connection values from `.env`. |
| holidays | Adds Maharashtra holiday information to summaries. |
| PySpark | Optional large-data aggregation mode; Pandas remains the normal mode. |
| cryptography | Hashes dashboard passwords safely. |
| Plotly | Draws the existing interactive dashboard charts. |
| pytest | Runs automated tests. |

## Setup

1. Create and activate a virtual environment.

   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```

2. Install packages.

   ```powershell
   pip install -r requirements.txt
   ```

3. Copy `.env.example` to `.env` and add your own values. Do not commit `.env`.
   Set `OPENAQ_API_KEY` if you plan to call OpenAQ v3. Database credentials must
   stay in environment variables, never in source code or YAML configuration.

4. Start PostgreSQL (normally port `5432`) and MongoDB (normally port `27017`),
   then create the relational schema.

   ```powershell
   python scripts/initialize_db.py
   ```

5. Run the pipeline.

   ```powershell
   python scripts/run_pipeline.py
   ```

6. Start the dashboard.

   ```powershell
   streamlit run app.py
   ```

   Open `http://localhost:8501` in your browser.

7. Run automated tests.

   ```powershell
   pytest -q
   ```

## Viva-ready explanation

- **What is OpenAQ?** It is an air-quality data platform. We use its API to get
  real measurement data instead of manually entering readings.
- **What is an API request?** Python uses `requests` to ask an API URL for data.
  The response status tells us whether the request worked.
- **What is JSON?** JSON is a structured text format returned by APIs. Python
  reads it as dictionaries and lists; Pandas turns it into a table.
- **Why two databases?** MongoDB keeps flexible raw JSON payloads. PostgreSQL
  stores cleaned, structured tables that are easier to query for charts and KPIs.
- **Why Pandas and NumPy?** Pandas cleans and groups tabular data. NumPy helps
  with reliable numerical calculations, including weather-distance matching.
- **How does the dashboard get data?** `app.py` calls small data-loading
  functions, which query PostgreSQL through `src/db.py`, then Streamlit shows the
  returned tables and chart data.

## Current limitations

- OpenAQ v3 requires an API key for live requests.
- The pipeline needs reachable PostgreSQL and MongoDB services to load data.
- PySpark is optional and requires a working Java installation; normal runs use
  Pandas when PySpark is unavailable.
