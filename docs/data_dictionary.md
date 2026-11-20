# Data Dictionary
## Air Quality Exposure Pattern Explorer

### 1. `stations`
Contains metadata for all active atmospheric monitoring stations.

| Column Name | Data Type | Constraint | Description | Example |
| :--- | :--- | :--- | :--- | :--- |
| `station_id` | VARCHAR(32) | PRIMARY KEY | Unique station identifier code | `PUNE-SHIV` |
| `station_name` | VARCHAR(128) | NOT NULL | Official name of the station | `Shivajinagar Station` |
| `city` | VARCHAR(64) | NOT NULL | Municipal city jurisdiction | `Pune` |
| `state` | VARCHAR(64) | NOT NULL | State administrative region | `Maharashtra` |
| `country` | VARCHAR(32) | NOT NULL | Country code or name | `India` |
| `latitude` | NUMERIC(9,6) | NOT NULL | Station latitude (WGS 84) | `18.531400` |
| `longitude` | NUMERIC(9,6) | NOT NULL | Station longitude (WGS 84) | `73.844600` |
| `elevation_m` | NUMERIC(7,2) | NULLABLE | Station elevation above mean sea level in meters | `560.00` |
| `location_type` | VARCHAR(64) | NULLABLE | Land-use classification | `Urban Commercial` |
| `associated_weather_station` | VARCHAR(64) | NULLABLE | Primary paired meteorological telemetry source | `Open-Meteo-Pune-Central` |
| `dominant_sources` | TEXT | NULLABLE | Dominant emissions characteristics | `Vehicular Exhaust, Commute` |
| `created_at` | TIMESTAMP | DEFAULT NOW | Record registration timestamp | `2026-10-01 00:00:00` |

---

### 2. `validated_readings`
Standardized, quality-flagged, individual observation records preserving raw values.

| Column Name | Data Type | Constraint | Description | Example |
| :--- | :--- | :--- | :--- | :--- |
| `reading_id` | VARCHAR(64) | PRIMARY KEY | Unique observation key (`station_time_pollutant`) | `PUNE-SHIV_202610010800_pm25` |
| `station_id` | VARCHAR(32) | FOREIGN KEY | Associated monitoring station | `PUNE-SHIV` |
| `timestamp_utc` | TIMESTAMP | NOT NULL | Coordinated Universal Time | `2026-10-01 02:30:00` |
| `timestamp_local` | TIMESTAMP | NOT NULL | Localized timestamp (Asia/Kolkata, UTC+5:30) | `2026-10-01 08:00:00` |
| `pollutant` | VARCHAR(16) | NOT NULL | Canonical pollutant code (`pm25`, `pm10`, `no2`, etc.) | `pm25` |
| `raw_value` | NUMERIC(10,3)| NULLABLE | Original concentration reported by source | `45.200` |
| `raw_unit` | VARCHAR(16) | NULLABLE | Original unit reported by source | `µg/m³` |
| `standardized_value`| NUMERIC(10,3)| NULLABLE | Normalized concentration (µg/m³; CO in mg/m³) | `45.200` |
| `standardized_unit` | VARCHAR(16) | NOT NULL | Standard canonical measurement unit | `µg/m³` |
| `quality_flag` | VARCHAR(32) | NOT NULL | Data quality classification | `VALID`, `OUT_OF_RANGE`, `STUCK_VALUE` |
| `flag_reason` | TEXT | NULLABLE | Explicit reasoning for non-valid classification | `Negative concentration (-12.5 < 0.0)` |
| `source_name` | VARCHAR(64) | NOT NULL | Origin API / telemetry provider | `OpenAQ` |
| `source_payload_id`| VARCHAR(64)| NULLABLE | Reference to raw unparsed MongoDB document | `uuid-payload-1234` |

---

### 3. `weather_observations`
Hourly surface meteorological telemetry.

| Column Name | Data Type | Constraint | Description | Example |
| :--- | :--- | :--- | :--- | :--- |
| `weather_id` | VARCHAR(64) | PRIMARY KEY | Unique weather observation key | `W_18.52_73.85_202610010800` |
| `weather_station_id`| VARCHAR(64) | NOT NULL | Meteorological source station | `Open-Meteo-Pune-Central` |
| `timestamp_utc` | TIMESTAMP | NOT NULL | Observation timestamp | `2026-10-01 08:00:00` |
| `temperature_c` | NUMERIC(5,2) | NULLABLE | Ambient 2-meter air temperature in °C | `27.40` |
| `relative_humidity_pct`| NUMERIC(5,2)| NULLABLE| Relative humidity percentage (0-100%) | `64.20` |
| `wind_speed_mps`| NUMERIC(5,2) | NULLABLE | 10-meter surface wind speed in m/s | `2.80` |
| `wind_direction_deg`| NUMERIC(5,1)| NULLABLE| Meteorological wind direction (0-360 degrees) | `245.0` |
| `surface_pressure_hpa`| NUMERIC(6,1)| NULLABLE| Barometric surface pressure in hPa | `1011.5` |
| `precipitation_mm`| NUMERIC(6,2)| NULLABLE | Cumulative hourly precipitation in mm | `0.00` |

---

### 4. `hourly_summary`
Aggregated hourly data combining air quality metrics and paired weather parameters.

| Column Name | Data Type | Constraint | Description |
| :--- | :--- | :--- | :--- |
| `hourly_summary_id`| VARCHAR(64) | PRIMARY KEY | Unique station-hour key |
| `station_id` | VARCHAR(32) | FOREIGN KEY | Associated station |
| `timestamp_utc` | TIMESTAMP | NOT NULL | Hourly rounded UTC timestamp |
| `timestamp_local` | TIMESTAMP | NOT NULL | Local timestamp |
| `date_local` | DATE | NOT NULL | Calendar date |
| `hour_of_day` | INTEGER | NOT NULL | Hour of day (0-23) |
| `day_of_week` | VARCHAR(16) | NOT NULL | Day name (Monday-Sunday) |
| `is_weekend` | BOOLEAN | NOT NULL | Weekend indicator |
| `is_holiday` | BOOLEAN | NOT NULL | Public holiday indicator (via `holidays` library) |
| `season` | VARCHAR(32) | NOT NULL | Climatological season (`Winter`, `Summer`, `Monsoon`, `Post-Monsoon`) |
| `pm25_mean` | NUMERIC(8,2) | NULLABLE | Mean PM2.5 concentration (µg/m³) |
| `pm25_min` | NUMERIC(8,2) | NULLABLE | Minimum observed PM2.5 in hour |
| `pm25_max` | NUMERIC(8,2) | NULLABLE | Maximum observed PM2.5 in hour |
| `pm10_mean` | NUMERIC(8,2) | NULLABLE | Mean PM10 concentration (µg/m³) |
| `no2_mean` | NUMERIC(8,2) | NULLABLE | Mean NO2 concentration (µg/m³) |
| `so2_mean` | NUMERIC(8,2) | NULLABLE | Mean SO2 concentration (µg/m³) |
| `co_mean` | NUMERIC(8,2) | NULLABLE | Mean CO concentration (mg/m³) |
| `o3_mean` | NUMERIC(8,2) | NULLABLE | Mean O3 concentration (µg/m³) |
| `valid_observation_count`| INTEGER | NOT NULL | Count of valid sensor readings in this hour |
| `hourly_completeness_pct`| NUMERIC(5,2)| NOT NULL | Observation completeness percentage |
| `weather_matched`| BOOLEAN | DEFAULT FALSE | Whether weather was successfully paired |
| `weather_distance_km`| NUMERIC(6,2)| NULLABLE | Distance to paired weather station in km |

---

### 5. `daily_summary`
Aggregated 24-hour summary enforcing the EPA/NAAQS 18-hour completeness rule.

| Column Name | Data Type | Description |
| :--- | :--- | :--- |
| `daily_summary_id` | VARCHAR(64) | Unique key (`station_date`) |
| `station_id` | VARCHAR(32) | Station identifier |
| `date_local` | DATE | Calendar date |
| `pm25_mean` | NUMERIC(8,2) | Valid daily mean PM2.5 (NULL if completeness < 75%) |
| `pm25_valid_hours` | INTEGER | Count of valid hours (must be $\ge 18$) |
| `pm25_completeness_pct` | NUMERIC(5,2) | Valid hour percentage |
| `pm25_is_valid_day`| BOOLEAN | True if $\ge 18$ valid hours recorded |
| `pm10_mean` | NUMERIC(8,2) | Valid daily mean PM10 |
| `pm10_is_valid_day`| BOOLEAN | True if $\ge 18$ valid hours recorded |
| `temp_avg_c` | NUMERIC(5,2) | Daily average temperature |
| `humidity_avg_pct`| NUMERIC(5,2) | Daily average humidity |
| `wind_speed_avg_mps`| NUMERIC(5,2) | Daily average wind speed |
| `precipitation_total_mm`| NUMERIC(6,2)| Total daily precipitation |

---

### 6. `exceedances`
Threshold breach incidents categorized by regulatory vs public health benchmarks.

| Column Name | Data Type | Description |
| :--- | :--- | :--- |
| `exceedance_id` | VARCHAR(64) | Unique exceedance record key |
| `station_id` | VARCHAR(32) | Station identifier |
| `date_local` | DATE | Date of breach |
| `pollutant` | VARCHAR(16) | Pollutant code (`pm25`, `pm10`, etc.) |
| `standard_name` | VARCHAR(64) | Benchmark (`NAAQS_24H` or `WHO_2021_24H`) |
| `standard_type` | VARCHAR(32) | Category (`REGULATORY_LIMIT` or `HEALTH_GUIDELINE`) |
| `threshold_value`| NUMERIC(8,2) | Benchmark threshold limit |
| `observed_mean` | NUMERIC(8,2) | Calculated 24-hour mean concentration |
| `exceedance_amount`| NUMERIC(8,2)| Excess over benchmark (`observed - threshold`) |
| `ratio_to_threshold`| NUMERIC(6,2)| Relative breach severity multiplier (`observed / threshold`) |
| `severity_level` | VARCHAR(32) | `MODERATE`, `HIGH`, `SEVERE`, `HAZARDOUS` |
