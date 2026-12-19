"""Extract national carbon-intensity and generation data from the UK Carbon Intensity API."""

from __future__ import annotations

import atexit
import time
from datetime import datetime
from typing import Any, TypeVar

import httpx

from carbon_elt.config import Settings, get_settings
from carbon_elt.models import GenerationReading, IntensityReading, RegionalIntensityReading

ReadingType = TypeVar("ReadingType", IntensityReading, GenerationReading, RegionalIntensityReading)

_http_client: httpx.Client | None = None


def _cleanup_http_client() -> None:
    """Close the HTTP client and release its resources."""
    global _http_client
    if _http_client is not None:
        _http_client.close()
        _http_client = None


def _get_http_client() -> httpx.Client:
    """Get or create a persistent HTTP client for connection pooling."""
    global _http_client
    if _http_client is None:
        _http_client = httpx.Client()
        atexit.register(_cleanup_http_client)
    return _http_client


def _fetch_with_retry(url: str, timeout: float, max_retries: int = 3) -> httpx.Response:
    """Fetch a URL with exponential backoff retry on transient errors."""
    client = _get_http_client()
    last_error: Exception | None = None
    for attempt in range(max_retries):
        try:
            response = client.get(url, timeout=timeout)
            response.raise_for_status()
            return response
        except (httpx.TimeoutException, httpx.ConnectError) as e:
            last_error = e
            if attempt < max_retries - 1:
                wait_time = 2**attempt
                time.sleep(wait_time)
        except httpx.HTTPStatusError as e:
            if e.response.status_code >= 500:
                last_error = e
                if attempt < max_retries - 1:
                    wait_time = 2**attempt
                    time.sleep(wait_time)
            else:
                raise
    raise last_error or RuntimeError("Fetch failed after all retries")


def parse_intensity(payload: dict[str, Any]) -> list[IntensityReading]:
    """Parse the ``/intensity`` JSON payload into typed readings."""
    readings: list[IntensityReading] = []
    for i, row in enumerate(payload.get("data", [])):
        try:
            intensity = row.get("intensity", {})
            readings.append(
                IntensityReading(
                    valid_from=row["from"],
                    valid_to=row["to"],
                    forecast=intensity.get("forecast"),
                    actual=intensity.get("actual"),
                    index=intensity.get("index", "unknown"),
                )
            )
        except KeyError as e:
            raise ValueError(f"Missing required field {e} in intensity data at index {i}") from e
    return readings


def _filter_readings(
    readings: list[ReadingType], min_timestamp: datetime | None = None
) -> list[ReadingType]:
    """Filter readings to only include those after min_timestamp."""
    if min_timestamp is None:
        return readings
    return [r for r in readings if r.valid_from >= min_timestamp]


def filter_intensity_readings(
    readings: list[IntensityReading], min_timestamp: datetime | None = None
) -> list[IntensityReading]:
    """Filter intensity readings to only include those after min_timestamp."""
    return _filter_readings(readings, min_timestamp)


def fetch_national_intensity(
    settings: Settings | None = None, since: datetime | None = None
) -> list[IntensityReading]:
    """Fetch national intensity readings; optionally filter to only records since a timestamp."""
    settings = settings or get_settings()
    url = f"{settings.carbon_api_base_url}/intensity"
    response = _fetch_with_retry(url, settings.request_timeout_seconds)
    readings = parse_intensity(response.json())
    return _filter_readings(readings, since)


def parse_generation(payload: dict[str, Any]) -> list[GenerationReading]:
    """Parse the ``/generation`` JSON payload into typed readings."""
    readings: list[GenerationReading] = []
    for i, row in enumerate(payload.get("data", [])):
        try:
            valid_from = row["from"]
            valid_to = row["to"]
            for fuel_type, percentage in row.get("generationmix", []):
                readings.append(
                    GenerationReading(
                        valid_from=valid_from,
                        valid_to=valid_to,
                        fuel_type=fuel_type,
                        percentage=percentage,
                    )
                )
        except KeyError as e:
            raise ValueError(f"Missing required field {e} in generation data at index {i}") from e
    return readings


def filter_generation_readings(
    readings: list[GenerationReading], min_timestamp: datetime | None = None
) -> list[GenerationReading]:
    """Filter generation readings to only include those after min_timestamp."""
    return _filter_readings(readings, min_timestamp)


def fetch_generation(
    settings: Settings | None = None, since: datetime | None = None
) -> list[GenerationReading]:
    """Fetch generation mix data; optionally filter to only records since a timestamp."""
    settings = settings or get_settings()
    url = f"{settings.carbon_api_base_url}/generation"
    response = _fetch_with_retry(url, settings.request_timeout_seconds)
    readings = parse_generation(response.json())
    return _filter_readings(readings, since)


def parse_regional_intensity(payload: dict[str, Any]) -> list[RegionalIntensityReading]:
    """Parse the ``/regional`` JSON payload into typed readings."""
    readings: list[RegionalIntensityReading] = []
    for i, row in enumerate(payload.get("data", [])):
        try:
            intensity = row.get("intensity", {})
            readings.append(
                RegionalIntensityReading(
                    valid_from=row["from"],
                    valid_to=row["to"],
                    region_code=row["regionid"],
                    forecast=intensity.get("forecast"),
                    actual=intensity.get("actual"),
                    index=intensity.get("index", "unknown"),
                )
            )
        except KeyError as e:
            raise ValueError(f"Missing required field {e} in regional data at index {i}") from e
    return readings


def filter_regional_intensity_readings(
    readings: list[RegionalIntensityReading], min_timestamp: datetime | None = None
) -> list[RegionalIntensityReading]:
    """Filter regional intensity readings to only include those after min_timestamp."""
    return _filter_readings(readings, min_timestamp)


def fetch_regional_intensity(
    settings: Settings | None = None, since: datetime | None = None
) -> list[RegionalIntensityReading]:
    """Fetch regional intensity data; optionally filter to only records since a timestamp."""
    settings = settings or get_settings()
    url = f"{settings.carbon_api_base_url}/regional"
    response = _fetch_with_retry(url, settings.request_timeout_seconds)
    readings = parse_regional_intensity(response.json())
    return _filter_readings(readings, since)
