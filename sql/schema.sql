-- 1. STATIONS TABLE
CREATE TABLE IF NOT EXISTS stations (
    station_id VARCHAR(32) PRIMARY KEY,
    station_name VARCHAR(128) NOT NULL,
    city VARCHAR(64) NOT NULL,
    state VARCHAR(64) NOT NULL,
    country VARCHAR(32) NOT NULL,
    latitude NUMERIC(9, 6) NOT NULL,
    longitude NUMERIC(9, 6) NOT NULL,
    elevation_m NUMERIC(7, 2),
    location_type VARCHAR(64),
    associated_weather_station VARCHAR(64),
    installation_date VARCHAR(32),
    dominant_sources TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- 2. VALIDATED READINGS TABLE (Standardized, Flagged, Raw Preserved)
CREATE TABLE IF NOT EXISTS validated_readings (
    reading_id VARCHAR(64) PRIMARY KEY,
    station_id VARCHAR(32) NOT NULL REFERENCES stations(station_id),
    timestamp_utc TIMESTAMP NOT NULL,
    timestamp_local TIMESTAMP NOT NULL,
    pollutant VARCHAR(16) NOT NULL,          -- pm25, pm10, no2, so2, co, o3
    raw_value NUMERIC(10, 3),
    raw_unit VARCHAR(16),
    standardized_value NUMERIC(10, 3),       -- normalized to µg/m³ (co in mg/m³)
    standardized_unit VARCHAR(16) NOT NULL,
    quality_flag VARCHAR(32) NOT NULL,       -- VALID, OUT_OF_RANGE, MISSING_VALUE, DUPLICATE, INVALID_TIMESTAMP, STUCK_VALUE
    flag_reason TEXT,
    source_name VARCHAR(64) DEFAULT 'OpenAQ',
    source_payload_id VARCHAR(64),           -- Reference to MongoDB raw document
    ingested_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uq_station_time_pollutant UNIQUE (station_id, timestamp_utc, pollutant)
);

-- 3. WEATHER OBSERVATIONS TABLE
CREATE TABLE IF NOT EXISTS weather_observations (
    weather_id VARCHAR(64) PRIMARY KEY,
    weather_station_id VARCHAR(64) NOT NULL,
    timestamp_utc TIMESTAMP NOT NULL,
    latitude NUMERIC(9, 6) NOT NULL,
    longitude NUMERIC(9, 6) NOT NULL,
    temperature_c NUMERIC(5, 2),
    relative_humidity_pct NUMERIC(5, 2),
    wind_speed_mps NUMERIC(5, 2),
    wind_direction_deg NUMERIC(5, 1),
    surface_pressure_hpa NUMERIC(6, 1),
    precipitation_mm NUMERIC(6, 2),
    solar_radiation_wm2 NUMERIC(6, 1),
    source_name VARCHAR(64) DEFAULT 'Open-Meteo',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uq_weather_station_time UNIQUE (weather_station_id, timestamp_utc)
);

-- 4. HOURLY SUMMARY TABLE (Aggregated Pollutants + Joined Weather)
CREATE TABLE IF NOT EXISTS hourly_summary (
    hourly_summary_id VARCHAR(64) PRIMARY KEY,
    station_id VARCHAR(32) NOT NULL REFERENCES stations(station_id),
    timestamp_utc TIMESTAMP NOT NULL,
    timestamp_local TIMESTAMP NOT NULL,
    date_local DATE NOT NULL,
    hour_of_day INTEGER NOT NULL,
    day_of_week VARCHAR(16) NOT NULL,
    is_weekend BOOLEAN NOT NULL,
    is_holiday BOOLEAN NOT NULL,
    season VARCHAR(32) NOT NULL,
    -- Pollutant metrics
    pm25_mean NUMERIC(8, 2),
    pm25_min NUMERIC(8, 2),
    pm25_max NUMERIC(8, 2),
    pm10_mean NUMERIC(8, 2),
    pm10_min NUMERIC(8, 2),
    pm10_max NUMERIC(8, 2),
    no2_mean NUMERIC(8, 2),
    so2_mean NUMERIC(8, 2),
    co_mean NUMERIC(8, 2),
    o3_mean NUMERIC(8, 2),
    valid_observation_count INTEGER NOT NULL,
    hourly_completeness_pct NUMERIC(5, 2) NOT NULL,
    -- Joined Weather Data
    temperature_c NUMERIC(5, 2),
    relative_humidity_pct NUMERIC(5, 2),
    wind_speed_mps NUMERIC(5, 2),
    wind_direction_deg NUMERIC(5, 1),
    precipitation_mm NUMERIC(6, 2),
    weather_matched BOOLEAN DEFAULT FALSE,
    weather_distance_km NUMERIC(6, 2),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uq_hourly_station_time UNIQUE (station_id, timestamp_utc)
);

-- 5. DAILY SUMMARY TABLE (Enforcing 18/24 Valid Hour Completeness)
CREATE TABLE IF NOT EXISTS daily_summary (
    daily_summary_id VARCHAR(64) PRIMARY KEY,
    station_id VARCHAR(32) NOT NULL REFERENCES stations(station_id),
    date_local DATE NOT NULL,
    day_of_week VARCHAR(16) NOT NULL,
    is_weekend BOOLEAN NOT NULL,
    is_holiday BOOLEAN NOT NULL,
    season VARCHAR(32) NOT NULL,
    -- PM2.5 daily aggregates
    pm25_mean NUMERIC(8, 2),
    pm25_min NUMERIC(8, 2),
    pm25_max NUMERIC(8, 2),
    pm25_valid_hours INTEGER DEFAULT 0,
    pm25_completeness_pct NUMERIC(5, 2) DEFAULT 0.0,
    pm25_is_valid_day BOOLEAN DEFAULT FALSE,  -- True if valid_hours >= 18 (75%)
    -- PM10 daily aggregates
    pm10_mean NUMERIC(8, 2),
    pm10_min NUMERIC(8, 2),
    pm10_max NUMERIC(8, 2),
    pm10_valid_hours INTEGER DEFAULT 0,
    pm10_completeness_pct NUMERIC(5, 2) DEFAULT 0.0,
    pm10_is_valid_day BOOLEAN DEFAULT FALSE,
    -- Other Pollutants
    no2_mean NUMERIC(8, 2),
    so2_mean NUMERIC(8, 2),
    co_mean NUMERIC(8, 2),
    o3_mean NUMERIC(8, 2),
    -- Daily Weather Averages
    temp_avg_c NUMERIC(5, 2),
    humidity_avg_pct NUMERIC(5, 2),
    wind_speed_avg_mps NUMERIC(5, 2),
    precipitation_total_mm NUMERIC(6, 2),
    -- Overall Quality Index
    overall_completeness_pct NUMERIC(5, 2),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uq_daily_station_date UNIQUE (station_id, date_local)
);

-- 6. EXCEEDANCES TABLE (NAAQS vs WHO Daily Standards)
CREATE TABLE IF NOT EXISTS exceedances (
    exceedance_id VARCHAR(64) PRIMARY KEY,
    daily_summary_id VARCHAR(64) NOT NULL REFERENCES daily_summary(daily_summary_id),
    station_id VARCHAR(32) NOT NULL REFERENCES stations(station_id),
    date_local DATE NOT NULL,
    pollutant VARCHAR(16) NOT NULL,
    standard_name VARCHAR(64) NOT NULL,      -- 'NAAQS_24H' or 'WHO_2021_24H'
    standard_type VARCHAR(32) NOT NULL,      -- 'REGULATORY_LIMIT' or 'HEALTH_GUIDELINE'
    threshold_value NUMERIC(8, 2) NOT NULL,
    observed_mean NUMERIC(8, 2) NOT NULL,
    exceedance_amount NUMERIC(8, 2) NOT NULL,
    ratio_to_threshold NUMERIC(6, 2) NOT NULL,
    unit VARCHAR(16) NOT NULL,
    severity_level VARCHAR(32) NOT NULL,     -- 'MODERATE', 'HIGH', 'SEVERE', 'HAZARDOUS'
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uq_exceedance UNIQUE (station_id, date_local, pollutant, standard_name)
);

-- 7. UNMATCHED RECORDS TABLE (Weather / AQ Spatiotemporal Mismatches)
CREATE TABLE IF NOT EXISTS unmatched_records (
    unmatched_id VARCHAR(64) PRIMARY KEY,
    record_type VARCHAR(32) NOT NULL,        -- 'AIR_QUALITY_WITHOUT_WEATHER' or 'WEATHER_WITHOUT_AQ'
    station_id VARCHAR(32),
    timestamp_utc TIMESTAMP NOT NULL,
    latitude NUMERIC(9, 6),
    longitude NUMERIC(9, 6),
    closest_distance_km NUMERIC(7, 2),
    closest_time_diff_minutes INTEGER,
    rejection_reason TEXT NOT NULL,          -- e.g. 'Distance exceeds 15km', 'Time diff exceeds 30m'
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- 8. DATA QUALITY REPORTS TABLE (Quality metrics per batch/day)
CREATE TABLE IF NOT EXISTS data_quality_reports (
    report_id VARCHAR(64) PRIMARY KEY,
    batch_id VARCHAR(64) NOT NULL,
    period_start TIMESTAMP NOT NULL,
    period_end TIMESTAMP NOT NULL,
    station_id VARCHAR(32),
    total_records INTEGER NOT NULL,
    valid_records INTEGER NOT NULL,
    valid_pct NUMERIC(5, 2) NOT NULL,
    out_of_range_count INTEGER DEFAULT 0,
    missing_value_count INTEGER DEFAULT 0,
    duplicate_count INTEGER DEFAULT 0,
    invalid_timestamp_count INTEGER DEFAULT 0,
    missing_interval_count INTEGER DEFAULT 0,
    stuck_sensor_count INTEGER DEFAULT 0,
    weather_match_attempted INTEGER DEFAULT 0,
    weather_match_successful INTEGER DEFAULT 0,
    weather_match_rate_pct NUMERIC(5, 2) DEFAULT 0.0,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- 9. INGESTION LOGS TABLE (Audit trail of ingestion pipelines)
CREATE TABLE IF NOT EXISTS ingestion_logs (
    log_id VARCHAR(64) PRIMARY KEY,
    batch_id VARCHAR(64) NOT NULL,
    source_name VARCHAR(64) NOT NULL,
    start_time TIMESTAMP NOT NULL,
    end_time TIMESTAMP,
    status VARCHAR(32) NOT NULL,             -- 'IN_PROGRESS', 'SUCCESS', 'FAILED', 'PARTIAL'
    records_fetched INTEGER DEFAULT 0,
    records_standardized INTEGER DEFAULT 0,
    records_validated INTEGER DEFAULT 0,
    records_persisted INTEGER DEFAULT 0,
    records_rejected INTEGER DEFAULT 0,
    execution_duration_sec NUMERIC(8, 2),
    error_message TEXT,
    metadata_json TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- INDEXES FOR QUERY OPTIMIZATION
CREATE INDEX IF NOT EXISTS idx_val_station_time ON validated_readings (station_id, timestamp_utc);
CREATE INDEX IF NOT EXISTS idx_val_pollutant_flag ON validated_readings (pollutant, quality_flag);
CREATE INDEX IF NOT EXISTS idx_weather_time ON weather_observations (timestamp_utc);
CREATE INDEX IF NOT EXISTS idx_hourly_station_time ON hourly_summary (station_id, timestamp_utc);
CREATE INDEX IF NOT EXISTS idx_hourly_date ON hourly_summary (date_local);
CREATE INDEX IF NOT EXISTS idx_daily_station_date ON daily_summary (station_id, date_local);
CREATE INDEX IF NOT EXISTS idx_daily_valid ON daily_summary (pm25_is_valid_day, pm10_is_valid_day);
CREATE INDEX IF NOT EXISTS idx_exceedances_date ON exceedances (date_local, pollutant);
CREATE INDEX IF NOT EXISTS idx_exceedances_station ON exceedances (station_id);
CREATE INDEX IF NOT EXISTS idx_dq_batch ON data_quality_reports (batch_id);
CREATE INDEX IF NOT EXISTS idx_ingest_batch ON ingestion_logs (batch_id);


-- 10. USERS TABLE (Authentication & Role-Based Access Control)

CREATE TABLE IF NOT EXISTS users (
    user_id VARCHAR(64) PRIMARY KEY,
    username VARCHAR(64) NOT NULL UNIQUE,
    email VARCHAR(128) NOT NULL UNIQUE,
    password_hash VARCHAR(255) NOT NULL,
    role VARCHAR(32) NOT NULL DEFAULT 'ANALYST',     -- 'ADMIN' or 'ANALYST'
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    last_login TIMESTAMP,
    CONSTRAINT chk_user_role CHECK (role IN ('ADMIN', 'ANALYST'))
);


-- 11. USER SESSIONS TABLE (PostgreSQL-backed Session Store with Expiration)

CREATE TABLE IF NOT EXISTS user_sessions (
    session_id VARCHAR(128) PRIMARY KEY,
    user_id VARCHAR(64) NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    expires_at TIMESTAMP NOT NULL,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    ip_address VARCHAR(64),
    user_agent TEXT
);

-- Authentication and Session Query Optimization Indexes
CREATE INDEX IF NOT EXISTS idx_users_username ON users (username);
CREATE INDEX IF NOT EXISTS idx_users_email ON users (email);
CREATE INDEX IF NOT EXISTS idx_users_role_active ON users (role, is_active);
CREATE INDEX IF NOT EXISTS idx_sessions_user ON user_sessions (user_id);
CREATE INDEX IF NOT EXISTS idx_sessions_lookup ON user_sessions (session_id, is_active, expires_at);
