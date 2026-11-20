"""
Synthetic Sample Dataset Generator
Creates realistic air quality and weather datasets for Pune & Pimpri-Chinchwad monitoring stations.
Simulates diurnal cycles, rush-hour emissions, photochemical reactions, industrial stack plumes,
winter inversions, and controlled edge-case anomalies for QA validation.
"""

import math
import random
from pathlib import Path
from datetime import datetime, timedelta
import pandas as pd
import numpy as np

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"


def generate_sample_datasets(days: int = 45, start_date: str = "2026-10-01"):
    """
    Generates sample_air_quality.csv and sample_weather.csv in data/ directory.
    """
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    random.seed(42)
    np.random.seed(42)

    start_dt = datetime.strptime(start_date, "%Y-%m-%d")
    total_hours = days * 24

    stations = [
        {"id": "PUNE-SHIV", "name": "Shivajinagar Station", "lat": 18.5314, "lon": 73.8446, "type": "traffic"},
        {"id": "PCMC-BHOS", "name": "Bhosari MIDC Station", "lat": 18.6298, "lon": 73.8478, "type": "industrial"},
        {"id": "PUNE-PASH", "name": "Pashan IITM Observatory", "lat": 18.5362, "lon": 73.8052, "type": "background"},
        {"id": "PCMC-NIGD", "name": "Nigdi Pradhikaran Station", "lat": 18.6517, "lon": 73.7711, "type": "suburban"},
        {"id": "PUNE-KATR", "name": "Katraj Zoo Basin Station", "lat": 18.4575, "lon": 73.8677, "type": "basin"},
        {"id": "PUNE-LOHE", "name": "Lohegaon Airport Station", "lat": 18.5822, "lon": 73.9197, "type": "aviation"},
    ]

    # 1. GENERATE WEATHER OBSERVATIONS
    weather_records = []
    base_lat, base_lon = 18.5204, 73.8567

    for h in range(total_hours):
        cur_time = start_dt + timedelta(hours=h)
        hour = cur_time.hour
        day_of_year = cur_time.timetuple().tm_yday

        # Seasonal temperature cycle (cooler in Nov, warmer in Oct)
        season_base_t = 28.0 - (cur_time.month - 10) * 3.5
        # Diurnal temperature cycle: min at 05:00, peak at 14:00
        diurnal_t = 6.0 * math.sin(math.pi * (hour - 8) / 12.0)
        temp_c = round(season_base_t + diurnal_t + np.random.normal(0, 0.8), 1)

        # Humidity inversely proportional to temperature
        humidity_pct = round(min(98.0, max(20.0, 75.0 - (temp_c - 20.0) * 2.2 + np.random.normal(0, 3.0))), 1)

        # Wind speed: calmer at night (1-2 m/s), breezier in afternoon (3-6 m/s)
        wind_speed_mps = round(max(0.5, 2.0 + 1.8 * math.sin(math.pi * (hour - 6) / 12.0) + np.random.exponential(0.6)), 1)
        # Wind direction: prevailing Westerly (240°) with diurnal shifts
        wind_deg = round((240.0 + 40.0 * math.sin(hour / 3.8) + np.random.normal(0, 15.0)) % 360, 1)

        # Pressure
        pressure_hpa = round(1012.0 - 0.05 * temp_c + np.random.normal(0, 1.2), 1)

        # Precipitation: occasional localized shower
        precip_mm = round(np.random.exponential(0.1), 1) if random.random() < 0.03 else 0.0

        weather_records.append({
            "weather_id": f"W_MET_{cur_time.strftime('%Y%m%d%H%M')}",
            "weather_station_id": "Open-Meteo-Pune-Central",
            "timestamp_utc": cur_time.strftime("%Y-%m-%d %H:%M:%S"),
            "latitude": base_lat,
            "longitude": base_lon,
            "temperature_c": temp_c,
            "relative_humidity_pct": humidity_pct,
            "wind_speed_mps": wind_speed_mps,
            "wind_direction_deg": wind_deg,
            "surface_pressure_hpa": pressure_hpa,
            "precipitation_mm": precip_mm,
            "source_name": "Open-Meteo-Synthetic-Demo"
        })

    weather_df = pd.DataFrame(weather_records)
    weather_csv_path = DATA_DIR / "sample_weather.csv"
    weather_df.to_csv(weather_csv_path, index=False)
    print(f"Generated {len(weather_df)} sample weather observations -> {weather_csv_path}")

    # 2. GENERATE AIR QUALITY MEASUREMENTS
    aq_records = []
    pollutants = ["pm25", "pm10", "no2", "so2", "co", "o3"]

    for st in stations:
        st_id = st["id"]
        st_type = st["type"]

        for h in range(total_hours):
            cur_time = start_dt + timedelta(hours=h)
            hour = cur_time.hour
            is_weekend = cur_time.weekday() in (5, 6)

            # Weather influence factor: low wind speed traps pollutants
            w_rec = weather_records[h]
            dispersion_factor = 1.0 / max(0.8, w_rec["wind_speed_mps"] * 0.4)
            inversion_boost = 1.4 if (hour in (5, 6, 7, 8) and cur_time.month in (11, 12, 1)) else 1.0

            # Traffic peak hours: 8-10 AM, 6-9 PM
            morning_rush = math.exp(-((hour - 9) ** 2) / 3.0)
            evening_rush = math.exp(-((hour - 20) ** 2) / 4.0)
            traffic_profile = 1.8 * morning_rush + 2.2 * evening_rush
            if is_weekend:
                traffic_profile *= 0.65

            # Station specific baseline
            if st_type == "traffic":
                base_pm25 = (42.0 + 28.0 * traffic_profile) * dispersion_factor * inversion_boost
                base_pm10 = base_pm25 * 1.75
                base_no2 = 35.0 + 40.0 * traffic_profile
                base_so2 = 18.0 + np.random.normal(0, 3)
                base_co = 1.2 + 1.4 * traffic_profile
                base_o3 = 25.0 + 35.0 * math.sin(math.pi * max(0, hour - 7) / 10.0)
            elif st_type == "industrial":
                # High SO2 and PM10
                base_pm25 = (55.0 + 15.0 * np.random.normal(0, 1)) * dispersion_factor * inversion_boost
                base_pm10 = base_pm25 * 2.1
                base_no2 = 45.0 + 10.0 * np.random.normal(0, 2)
                base_so2 = 55.0 + 30.0 * dispersion_factor  # Industrial boilers
                base_co = 1.8 + 0.6 * np.random.normal(0, 0.2)
                base_o3 = 20.0 + 20.0 * math.sin(math.pi * max(0, hour - 8) / 9.0)
            elif st_type == "background":
                # Cleaner baseline, high photochemical ozone
                base_pm25 = (18.0 + 8.0 * np.random.normal(0, 1)) * dispersion_factor
                base_pm10 = base_pm25 * 1.5
                base_no2 = 12.0 + 5.0 * traffic_profile
                base_so2 = 8.0 + np.random.normal(0, 1)
                base_co = 0.5 + 0.2 * np.random.normal(0, 0.05)
                # Strong daytime photochemical Ozone formation
                base_o3 = 30.0 + 65.0 * max(0, math.sin(math.pi * (hour - 8) / 9.0))
            elif st_type == "basin":
                # Katraj valley trapping
                base_pm25 = (48.0 + 18.0 * traffic_profile) * dispersion_factor * (inversion_boost * 1.25)
                base_pm10 = base_pm25 * 1.8
                base_no2 = 28.0 + 20.0 * traffic_profile
                base_so2 = 16.0 + np.random.normal(0, 2)
                base_co = 1.1 + 0.7 * traffic_profile
                base_o3 = 22.0 + 30.0 * max(0, math.sin(math.pi * (hour - 8) / 9.0))
            else:
                # Suburban / Aviation
                base_pm25 = (34.0 + 16.0 * traffic_profile) * dispersion_factor * inversion_boost
                base_pm10 = base_pm25 * 1.65
                base_no2 = 26.0 + 18.0 * traffic_profile
                base_so2 = 14.0 + np.random.normal(0, 2)
                base_co = 0.9 + 0.5 * traffic_profile
                base_o3 = 28.0 + 40.0 * max(0, math.sin(math.pi * (hour - 8) / 9.0))

            vals = {
                "pm25": max(1.0, round(base_pm25 + np.random.normal(0, 4.0), 2)),
                "pm10": max(2.0, round(base_pm10 + np.random.normal(0, 7.0), 2)),
                "no2": max(1.0, round(base_no2 + np.random.normal(0, 3.5), 2)),
                "so2": max(1.0, round(base_so2 + np.random.normal(0, 2.0), 2)),
                "co": max(0.1, round(base_co + np.random.normal(0, 0.1), 3)),
                "o3": max(1.0, round(base_o3 + np.random.normal(0, 4.0), 2)),
            }

            for pol in pollutants:
                unit = "mg/m³" if pol == "co" else "µg/m³"
                v = vals[pol]

                # Introduce intentional controlled anomalies for QA testing
                # 1. Negative reading test (at hour 120 on SHIV)
                if h == 120 and st_id == "PUNE-SHIV" and pol == "pm25":
                    v = -15.0
                # 2. Out-of-range sensor spike (at hour 250 on BHOS)
                elif h == 250 and st_id == "PCMC-BHOS" and pol == "pm10":
                    v = 2850.0
                # 3. Stuck sensor flatline (at hour 300 to 308 on NIGD for NO2)
                elif 300 <= h <= 308 and st_id == "PCMC-NIGD" and pol == "no2":
                    v = 42.50
                # 4. Unit variation: test conversion from ppb for NO2
                elif h % 150 == 0 and pol == "no2":
                    unit = "ppb"
                    # 1 ppb NO2 = 1.8813 µg/m³
                    v = round(v / 1.8813, 2)
                # 5. Missing value
                elif h == 420 and pol == "pm25":
                    v = None

                # 6. Simulate missing interval gap (skip h == 500 for PASH)
                if h == 500 and st_id == "PUNE-PASH":
                    continue

                aq_records.append({
                    "station_id": st_id,
                    "station_name": st["name"],
                    "timestamp_utc": cur_time.strftime("%Y-%m-%d %H:%M:%S"),
                    "pollutant": pol,
                    "value": v,
                    "unit": unit,
                    "source_name": "Synthetic-Demo-Generator"
                })

    # Add 1 duplicate record to test duplicate detection
    if aq_records:
        dup = aq_records[50].copy()
        aq_records.append(dup)

    aq_df = pd.DataFrame(aq_records)
    aq_csv_path = DATA_DIR / "sample_air_quality.csv"
    aq_df.to_csv(aq_csv_path, index=False)
    print(f"Generated {len(aq_df)} sample air quality measurements -> {aq_csv_path}")


if __name__ == "__main__":
    generate_sample_datasets()
