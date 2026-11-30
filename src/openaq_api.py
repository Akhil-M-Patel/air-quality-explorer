"""Small client for fetching OpenAQ v3 measurements.

This module only talks to the OpenAQ API and converts its JSON response into
plain dictionaries. Database storage belongs to ``src.ingest``.
"""

import os
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

import requests

from src.utils import get_logger


logger = get_logger("openaq_api")
SUPPORTED_POLLUTANTS = {"pm25", "pm10", "no2", "so2", "co", "o3"}


class OpenAQClient:
    """Fetches OpenAQ locations and sensor readings for the configured area."""

    def __init__(self, config: Dict[str, Any], session: Optional[requests.Session] = None):
        settings = config.get("api", {}).get("openaq", {})
        self.base_url = settings.get("base_url", "https://api.openaq.org/v3").rstrip("/")
        self.country = settings.get("country", "IN")
        self.latitude = float(settings.get("latitude", 18.5204))
        self.longitude = float(settings.get("longitude", 73.8567))
        self.radius = min(int(settings.get("radius_meters", 25000)), 25000)
        self.timeout = int(settings.get("timeout_seconds", 15))
        self.session = session or requests.Session()

    def fetch_measurements(
        self,
        city: str,
        start_date: Optional[str],
        end_date: Optional[str],
        limit: int,
    ) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], Dict[str, Any], Optional[str]]:
        """Return normalized records, discovered stations, raw JSON, and an error."""
        api_key = os.getenv("OPENAQ_API_KEY", "")
        if not api_key:
            return [], [], {}, "OPENAQ_API_KEY is required for OpenAQ v3 requests."

        if not start_date and not end_date:
            end_date = datetime.now(timezone.utc).strftime("%Y-%m-%d")
            start_date = (datetime.now(timezone.utc) - timedelta(days=7)).strftime("%Y-%m-%d")

        headers = {"User-Agent": "AirQualityExposureExplorer/1.0", "X-API-Key": api_key}
        location_params = {
            "coordinates": f"{self.latitude},{self.longitude}",
            "radius": self.radius,
            "limit": 100,
            "page": 1,
            "iso": self.country,
        }

        try:
            response = self.session.get(
                f"{self.base_url}/locations",
                headers=headers,
                params=location_params,
                timeout=self.timeout,
            )
            if response.status_code != 200:
                return [], [], {}, f"OpenAQ locations HTTP {response.status_code}: {response.text[:200]}"

            locations = response.json()
            records: List[Dict[str, Any]] = []
            stations: List[Dict[str, Any]] = []
            raw_payload: Dict[str, Any] = {"locations": locations, "sensor_measurements": []}

            for location in locations.get("results", []):
                if len(records) >= limit:
                    break
                station = self._station_from_location(location, city)
                if station is None:
                    continue
                stations.append(station)

                for sensor in location.get("sensors", []):
                    if len(records) >= limit:
                        break
                    parameter = sensor.get("parameter") or {}
                    if parameter.get("name", "").lower() not in SUPPORTED_POLLUTANTS:
                        continue
                    measurements, sensor_payload = self._fetch_sensor(
                        sensor.get("id"), headers, start_date, end_date, limit - len(records)
                    )
                    if sensor_payload:
                        raw_payload["sensor_measurements"].append(
                            {"location_id": location.get("id"), "sensor_id": sensor.get("id"), "payload": sensor_payload}
                        )
                    records.extend(self._records_from_sensor(measurements, location, parameter, station["station_id"]))

            error = None if records else "OpenAQ v3 returned no supported air-quality measurements for this search area."
            return records, stations, raw_payload, error
        except requests.RequestException as error:
            return [], [], {}, f"OpenAQ connection error: {error}"
        except ValueError as error:
            return [], [], {}, f"OpenAQ returned invalid JSON: {error}"

    def _fetch_sensor(
        self, sensor_id: Any, headers: Dict[str, str], start_date: Optional[str], end_date: Optional[str], remaining: int
    ) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
        if not sensor_id or remaining <= 0:
            return [], {}
        params: Dict[str, Any] = {"limit": min(100, remaining), "page": 1}
        if start_date:
            params["datetime_from"] = f"{start_date}T00:00:00Z"
        if end_date:
            params["datetime_to"] = f"{end_date}T23:59:59Z"
        response = self.session.get(
            f"{self.base_url}/sensors/{sensor_id}/measurements", headers=headers, params=params, timeout=self.timeout
        )
        if response.status_code != 200:
            logger.warning("OpenAQ sensor %s returned HTTP %s.", sensor_id, response.status_code)
            return [], {}
        payload = response.json()
        return payload.get("results", []), payload

    def _station_from_location(self, location: Dict[str, Any], city: str) -> Optional[Dict[str, Any]]:
        coordinates = location.get("coordinates") or {}
        if not location.get("id") or coordinates.get("latitude") is None or coordinates.get("longitude") is None:
            return None
        country = location.get("country") or {}
        station_id = f"OPENAQ-{location['id']}"
        return {
            "station_id": station_id,
            "station_name": location.get("name") or station_id,
            "city": location.get("locality") or city,
            "state": "Unknown",
            "country": country.get("name") or self.country,
            "latitude": coordinates["latitude"],
            "longitude": coordinates["longitude"],
            "elevation_m": None,
            "location_type": "OpenAQ monitoring location",
            "associated_weather_station": None,
            "installation_date": (location.get("datetimeFirst") or {}).get("utc"),
            "dominant_sources": "OpenAQ v3",
        }

    @staticmethod
    def _records_from_sensor(
        measurements: List[Dict[str, Any]], location: Dict[str, Any], parameter: Dict[str, Any], station_id: str
    ) -> List[Dict[str, Any]]:
        records = []
        coordinates = location.get("coordinates") or {}
        for measurement in measurements:
            measurement_parameter = measurement.get("parameter") or parameter
            timestamp = ((measurement.get("period") or {}).get("datetimeTo") or {}).get("utc")
            if measurement.get("value") is None or not timestamp:
                continue
            records.append(
                {
                    "station_id": station_id,
                    "station_name": location.get("name"),
                    "pollutant": measurement_parameter.get("name"),
                    "value": measurement.get("value"),
                    "unit": measurement_parameter.get("units"),
                    "timestamp_utc": timestamp,
                    "latitude": coordinates.get("latitude"),
                    "longitude": coordinates.get("longitude"),
                    "source_name": "OpenAQ v3",
                }
            )
        return records
