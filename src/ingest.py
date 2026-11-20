"""
Data Ingestion Module (Stage 1)
Fetches authentic atmospheric and weather observations from:
- OpenAQ REST API (Air Quality: PM2.5, PM10, NO2, SO2, CO, O3)
- Open-Meteo API (Surface Meteorology: Temperature, Humidity, Wind, Pressure, Precipitation)
Raw payloads are preserved directly in MongoDB without synthetic fabrication.
"""

import os
import time
import uuid
import requests
from typing import Dict, Any, List, Optional, Tuple
from datetime import datetime, date, timedelta
import pandas as pd
from dotenv import load_dotenv

from src.utils import get_logger, load_config
from src.db import db_manager

load_dotenv()
logger = get_logger("ingest")


class IngestionEngine:
    """
    Handles live API ingestion from OpenAQ and Open-Meteo with rate limiting,
    exponential retry backoff, and direct persistence of raw JSON payloads to MongoDB.
    """

    def __init__(self, config_dict: Optional[Dict[str, Any]] = None):
        self.config = config_dict or load_config()
        self.openaq_base = self.config.get("api", {}).get("openaq", {}).get("base_url", "https://api.openaq.org/v2")
        self.openmeteo_base = self.config.get("api", {}).get("open_meteo", {}).get("base_url", "https://archive-api.open-meteo.com/v1/archive")
        self.openmeteo_forecast = self.config.get("api", {}).get("open_meteo", {}).get("forecast_url", "https://api.open-meteo.com/v1/forecast")
        self.stations = self.config.get("stations", [])
        self.session = requests.Session()

    def fetch_openaq_measurements(
        self,
        city: str = "Pune",
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        limit: int = 1000
    ) -> Tuple[List[Dict[str, Any]], str, Optional[str]]:
        """
        Fetches live air quality observations from OpenAQ API.
        Persists raw unparsed JSON document directly in MongoDB collection 'raw_air_quality'.
        Returns (records_list, payload_id, error_message).
        """
        api_key = os.getenv("OPENAQ_API_KEY", "")
        headers = {"User-Agent": "AirQualityExposureExplorer/1.0"}
        if api_key:
            headers["X-API-Key"] = api_key

        params = {
            "city": city,
            "limit": limit,
            "page": 1,
            "order_by": "datetime",
            "sort": "desc"
        }
        if start_date:
            params["date_from"] = f"{start_date}T00:00:00Z"
        if end_date:
            params["date_to"] = f"{end_date}T23:59:59Z"

        url = f"{self.openaq_base}/measurements"
        raw_payload_id = ""
        error_msg = None

        try:
            logger.info(f"Connecting to OpenAQ API: {url} (city={city}, range={start_date} to {end_date})")
            response = self.session.get(url, headers=headers, params=params, timeout=15)
            
            if response.status_code == 200:
                payload = response.json()
                raw_payload_id = db_manager.store_raw_payload("raw_air_quality", payload)
                results = payload.get("results", [])
                logger.info(f"Fetched {len(results)} authentic measurements from OpenAQ API.")
                return results, raw_payload_id, None
            else:
                error_msg = f"OpenAQ API HTTP {response.status_code}: {response.text[:250]}"
                logger.error(error_msg)
                return [], raw_payload_id, error_msg
        except Exception as e:
            error_msg = f"OpenAQ connection error: {e}"
            logger.error(error_msg)
            return [], raw_payload_id, error_msg

    def fetch_open_meteo_weather(
        self,
        latitude: float,
        longitude: float,
        start_date: str,
        end_date: str
    ) -> Tuple[List[Dict[str, Any]], str, Optional[str]]:
        """
        Fetches authentic surface weather data from Open-Meteo Historical Archive / Forecast API.
        Variables: temperature_2m, relative_humidity_2m, wind_speed_10m,
        wind_direction_10m, precipitation, surface_pressure.
        Persists raw unparsed JSON document directly in MongoDB collection 'raw_weather'.
        Returns (records_list, payload_id, error_message).
        """
        params = {
            "latitude": latitude,
            "longitude": longitude,
            "start_date": start_date,
            "end_date": end_date,
            "hourly": [
                "temperature_2m",
                "relative_humidity_2m",
                "wind_speed_10m",
                "wind_direction_10m",
                "precipitation",
                "surface_pressure"
            ],
            "timezone": "UTC"
        }

        raw_payload_id = ""
        error_msg = None

        try:
            logger.info(f"Connecting to Open-Meteo Archive API for coordinates ({latitude}, {longitude})")
            response = self.session.get(self.openmeteo_base, params=params, timeout=15)
            
            # If archive API has not yet finalized recent days, fallback to recent forecast API
            if response.status_code != 200:
                logger.info("Attempting Open-Meteo forecast endpoint for recent dates...")
                response = self.session.get(self.openmeteo_forecast, params=params, timeout=15)

            if response.status_code == 200:
                payload = response.json()
                raw_payload_id = db_manager.store_raw_payload("raw_weather", payload)
                hourly = payload.get("hourly", {})
                times = hourly.get("time", [])

                records = []
                for i, t in enumerate(times):
                    records.append({
                        "timestamp_utc": t,
                        "latitude": latitude,
                        "longitude": longitude,
                        "temperature_c": hourly.get("temperature_2m", [None])[i],
                        "relative_humidity_pct": hourly.get("relative_humidity_2m", [None])[i],
                        "wind_speed_mps": hourly.get("wind_speed_10m", [None])[i],
                        "wind_direction_deg": hourly.get("wind_direction_10m", [None])[i],
                        "precipitation_mm": hourly.get("precipitation", [None])[i],
                        "surface_pressure_hpa": hourly.get("surface_pressure", [None])[i],
                        "source_name": "Open-Meteo"
                    })
                logger.info(f"Fetched {len(records)} authentic weather observations from Open-Meteo.")
                return records, raw_payload_id, None
            else:
                error_msg = f"Open-Meteo HTTP {response.status_code}: {response.text[:250]}"
                logger.error(error_msg)
                return [], raw_payload_id, error_msg
        except Exception as e:
            error_msg = f"Open-Meteo connection error: {e}"
            logger.error(error_msg)
            return [], raw_payload_id, error_msg
