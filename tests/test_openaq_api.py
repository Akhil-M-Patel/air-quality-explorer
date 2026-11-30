"""Tests for OpenAQ request and JSON parsing without making a live API call."""

from src.openaq_api import OpenAQClient


class FakeResponse:
    def __init__(self, payload, status_code=200):
        self.payload = payload
        self.status_code = status_code
        self.text = "test response"

    def json(self):
        return self.payload


class FakeSession:
    def get(self, url, **kwargs):
        if url.endswith("/locations"):
            return FakeResponse(
                {
                    "results": [
                        {
                            "id": 7,
                            "name": "Test station",
                            "locality": "Pune",
                            "country": {"name": "India"},
                            "coordinates": {"latitude": 18.52, "longitude": 73.85},
                            "sensors": [{"id": 11, "parameter": {"name": "pm25", "units": "µg/m³"}}],
                        }
                    ]
                }
            )
        return FakeResponse(
            {
                "results": [
                    {
                        "value": 42.5,
                        "parameter": {"name": "pm25", "units": "µg/m³"},
                        "period": {"datetimeTo": {"utc": "2025-01-01T00:00:00Z"}},
                    }
                ]
            }
        )


def test_openaq_client_converts_json_to_measurement_records(monkeypatch):
    monkeypatch.setenv("OPENAQ_API_KEY", "test-key")
    client = OpenAQClient({"api": {"openaq": {}}}, session=FakeSession())

    records, stations, payload, error = client.fetch_measurements("Pune", "2025-01-01", "2025-01-01", 10)

    assert error is None
    assert records[0]["station_id"] == "OPENAQ-7"
    assert records[0]["value"] == 42.5
    assert stations[0]["station_name"] == "Test station"
    assert payload["sensor_measurements"]


def test_openaq_client_requires_api_key(monkeypatch):
    monkeypatch.delenv("OPENAQ_API_KEY", raising=False)
    client = OpenAQClient({"api": {"openaq": {}}}, session=FakeSession())

    records, stations, payload, error = client.fetch_measurements("Pune", None, None, 10)

    assert records == []
    assert stations == []
    assert payload == {}
    assert "OPENAQ_API_KEY" in error
