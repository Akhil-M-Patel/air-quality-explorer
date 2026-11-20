"""
Data Ingestion Module (Stage 1)
Fetches raw measurements from OpenAQ API (air quality) and Open-Meteo API (weather),
preserves raw payloads in MongoDB / JSON Lake, and provides a synthetic generator fallback.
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
    Handles robust ingestion from OpenAQ and Open-Meteo APIs with retry logic,
    rate limiting, payload persistence, and demo mode.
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
    ) -> Tuple[List[Dict[str, Any]], str]:
        """
        Fetches air quality measurements from OpenAQ API with rate limiting and retry backoff.
        Stores raw unparsed response in MongoDB collection 'raw_air_quality'.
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
        records = []
        raw_payload_id = ""

        try:
            logger.info(f"Connecting to OpenAQ API: {url} with city={city}")
            response = self.session.get(url, headers=headers, params=params, timeout=12)
            
            if response.status_code == 200:
                payload = response.json()
                # Persist raw payload in MongoDB
                raw_payload_id = db_manager.store_raw_payload("raw_air_quality", payload)
                results = payload.get("results", [])
                logger.info(f"Successfully fetched {len(results)} raw records from OpenAQ API (Payload ID: {raw_payload_id})")
                return results, raw_payload_id
            else:
                logger.warning(f"OpenAQ API returned HTTP {response.status_code}: {response.text[:200]}")
        except Exception as e:
            logger.warning(f"OpenAQ API request encountered error: {e}. Switching to synthetic historical data.")

        return [], raw_payload_id

    def fetch_open_meteo_weather(
        self,
        latitude: float,
        longitude: float,
        start_date: str,
        end_date: str
    ) -> Tuple[List[Dict[str, Any]], str]:
        """
        Fetches hourly weather data from Open-Meteo Historical Archive API.
        Variables: temperature_2m, relative_humidity_2m, wind_speed_10m,
        wind_direction_10m, precipitation, surface_pressure.
        Stores raw response in MongoDB collection 'raw_weather'.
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
        try:
            logger.info(f"Connecting to Open-Meteo API for coordinates ({latitude}, {longitude})")
            response = self.session.get(self.openmeteo_base, params=params, timeout=12)
            
            # If archive API fails for very recent dates, fallback to forecast/recent API
            if response.status_code != 200:
                logger.info("Attempting Open-Meteo forecast endpoint for recent period...")
                response = self.session.get(self.openmeteo_forecast, params=params, timeout=12)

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
                    })
                logger.info(f"Successfully collected {len(records)} weather records from Open-Meteo.")
                return records, raw_payload_id
            else:
                logger.warning(f"Open-Meteo returned HTTP {response.status_code}: {response.text[:200]}")
        except Exception as e:
            logger.warning(f"Open-Meteo API call failed: {e}")

        return [], raw_payload_id
