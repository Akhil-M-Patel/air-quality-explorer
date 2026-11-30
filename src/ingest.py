"""ETL extraction coordinator.

OpenAQ request and JSON parsing live in ``openaq_api.py``. This module keeps
the database-facing ingestion steps together: raw payload storage and MongoDB
fallback reads.
"""

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

import requests
from dotenv import load_dotenv

from src.db import db_manager
from src.openaq_api import OpenAQClient
from src.utils import get_logger, load_config


load_dotenv()
logger = get_logger("ingest")


class IngestionEngine:
    """Extracts air-quality and weather data, then saves original API JSON."""

    def __init__(self, config_dict: Optional[Dict[str, Any]] = None):
        self.config = config_dict or load_config()
        mongo_config = self.config.get("database", {}).get("mongodb", {})
        collections = mongo_config.get("collections", {})
        self.measurement_collection = collections.get("raw_measurements", "raw_measurements")
        self.weather_collection = collections.get("raw_weather", "raw_weather")
        weather_config = self.config.get("api", {}).get("open_meteo", {})
        self.weather_archive_url = weather_config.get("base_url", "https://archive-api.open-meteo.com/v1/archive")
        self.weather_forecast_url = weather_config.get("forecast_url", "https://api.open-meteo.com/v1/forecast")
        self.weather_timeout = int(weather_config.get("timeout_seconds", 15))
        self.session = requests.Session()
        self.openaq = OpenAQClient(self.config, self.session)
        self.discovered_stations: List[Dict[str, Any]] = []

    def fetch_openaq_measurements(
        self,
        city: str = "Pune",
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        limit: int = 1000,
    ) -> Tuple[List[Dict[str, Any]], str, Optional[str]]:
        """Fetch OpenAQ records, save the original JSON, or use MongoDB fallback data."""
        records, stations, raw_payload, error = self.openaq.fetch_measurements(city, start_date, end_date, limit)
        self.discovered_stations = stations
        payload_id = ""

        if raw_payload:
            payload_id = db_manager.store_raw_payload(self.measurement_collection, raw_payload)
        if records:
            logger.info("Fetched %s OpenAQ measurements from %s locations.", len(records), len(stations))
            return records, payload_id, None

        lake_records, lake_payload_id = self._load_lake_measurements(start_date, end_date, limit)
        if lake_records:
            return lake_records, lake_payload_id, None
        return [], payload_id, error

    def _load_lake_measurements(
        self, start_date: Optional[str], end_date: Optional[str], limit: int
    ) -> Tuple[List[Dict[str, Any]], str]:
        """Read previously saved authentic OpenAQ records when the live API is unavailable."""
        client = db_manager.mongo_client
        if client is None:
            return [], ""
        try:
            collection = self._find_collection(client, ["raw_openaq", self.measurement_collection, "raw_air_quality"])
            if collection is None:
                return [], ""

            query: Dict[str, Any] = {}
            if start_date:
                query["datetime"] = {"$gte": f"{start_date}T00:00:00Z"}
                if end_date:
                    query["datetime"]["$lte"] = f"{end_date}T23:59:59Z"
            records = list(collection.find(query, {"_id": 0}).limit(limit or 5000))
            if not records:
                records = list(collection.find({}, {"_id": 0}).sort("datetime", -1).limit(limit or 5000))
            if not records:
                return [], ""

            payload_id = db_manager.store_raw_payload(
                self.measurement_collection,
                {"source": "MongoDB raw lake", "source_collection": collection.full_name, "record_count": len(records)},
            )
            logger.info("Loaded %s stored OpenAQ records from MongoDB.", len(records))
            return records, payload_id
        except Exception as error:
            logger.warning("Could not read OpenAQ fallback data from MongoDB: %s", error)
            return [], ""

    def fetch_open_meteo_weather(
        self, latitude: float, longitude: float, start_date: str, end_date: str
    ) -> Tuple[List[Dict[str, Any]], str, Optional[str]]:
        """Fetch Open-Meteo hourly weather JSON and convert it into reading dictionaries."""
        params = {
            "latitude": latitude,
            "longitude": longitude,
            "start_date": start_date,
            "end_date": end_date,
            "hourly": [
                "temperature_2m", "relative_humidity_2m", "wind_speed_10m",
                "wind_direction_10m", "precipitation", "surface_pressure",
            ],
            "timezone": "UTC",
        }
        payload, error = self._request_weather(params)
        if payload:
            payload_id = db_manager.store_raw_payload(self.weather_collection, payload)
            return self._weather_records(payload, latitude, longitude), payload_id, None

        records, payload_id = self._load_lake_weather(latitude, longitude)
        return records, payload_id, None if records else error

    def _request_weather(self, params: Dict[str, Any]) -> Tuple[Dict[str, Any], Optional[str]]:
        """Try archive data first, then the forecast endpoint for recent dates."""
        try:
            response = self.session.get(self.weather_archive_url, params=params, timeout=self.weather_timeout)
            if response.status_code != 200:
                response = self.session.get(self.weather_forecast_url, params=params, timeout=self.weather_timeout)
            if response.status_code == 200:
                return response.json(), None
            return {}, f"Open-Meteo HTTP {response.status_code}: {response.text[:200]}"
        except (requests.RequestException, ValueError) as error:
            return {}, f"Open-Meteo connection error: {error}"

    @staticmethod
    def _weather_records(payload: Dict[str, Any], latitude: float, longitude: float) -> List[Dict[str, Any]]:
        hourly = payload.get("hourly", {})
        records = []
        for index, timestamp in enumerate(hourly.get("time", [])):
            records.append(
                {
                    "timestamp_utc": timestamp,
                    "latitude": latitude,
                    "longitude": longitude,
                    "temperature_c": IngestionEngine._hourly_value(hourly, "temperature_2m", index),
                    "relative_humidity_pct": IngestionEngine._hourly_value(hourly, "relative_humidity_2m", index),
                    "wind_speed_mps": IngestionEngine._hourly_value(hourly, "wind_speed_10m", index),
                    "wind_direction_deg": IngestionEngine._hourly_value(hourly, "wind_direction_10m", index),
                    "precipitation_mm": IngestionEngine._hourly_value(hourly, "precipitation", index),
                    "surface_pressure_hpa": IngestionEngine._hourly_value(hourly, "surface_pressure", index),
                    "source_name": "Open-Meteo",
                }
            )
        return records

    @staticmethod
    def _hourly_value(hourly: Dict[str, Any], name: str, index: int) -> Any:
        values = hourly.get(name, [])
        return values[index] if index < len(values) else None

    def _load_lake_weather(self, latitude: float, longitude: float) -> Tuple[List[Dict[str, Any]], str]:
        """Read saved weather records if Open-Meteo is unavailable."""
        client = db_manager.mongo_client
        if client is None:
            return [], ""
        try:
            collection = self._find_collection(client, [self.weather_collection])
            if collection is None:
                return [], ""
            documents = list(collection.find({}, {"_id": 0}).limit(1000))
            records = []
            for document in documents:
                records.append(
                    {
                        "timestamp_utc": document.get("datetime") or document.get("timestamp_utc"),
                        "latitude": latitude,
                        "longitude": longitude,
                        "temperature_c": document.get("temp", document.get("temperature_c")),
                        "relative_humidity_pct": document.get("humidity", document.get("relative_humidity_pct")),
                        "wind_speed_mps": document.get("wind_speed", document.get("wind_speed_mps")),
                        "wind_direction_deg": document.get("wind_direction", document.get("wind_direction_deg", 180.0)),
                        "precipitation_mm": document.get("rain", document.get("precipitation_mm", 0.0)),
                        "surface_pressure_hpa": document.get("surface_pressure_hpa", 1013.25),
                        "source_name": "Open-Meteo lake",
                    }
                )
            payload_id = db_manager.store_raw_payload(
                self.weather_collection,
                {"source": "MongoDB raw lake", "retrieved_at": datetime.now(timezone.utc).isoformat(), "record_count": len(records)},
            )
            return records, payload_id
        except Exception as error:
            logger.warning("Could not read weather fallback data from MongoDB: %s", error)
            return [], ""

    @staticmethod
    def _find_collection(client: Any, collection_names: List[str]) -> Any:
        """Find the first non-empty configured raw collection in known project databases."""
        database_names = client.list_database_names()
        for database_name in [db_manager.mongo_db.name if db_manager.mongo_db is not None else None, "aq_raw", "air_quality_lake"]:
            if not database_name or database_name not in database_names:
                continue
            database = client[database_name]
            for collection_name in collection_names:
                if collection_name in database.list_collection_names() and database[collection_name].count_documents({}) > 0:
                    return database[collection_name]
        return None
