"""Tests for parsing carbon-intensity API payloads (no network access)."""

from __future__ import annotations

from datetime import UTC, datetime
from unittest.mock import MagicMock, patch

import httpx
import pytest

from carbon_elt.extract import (
    _fetch_with_retry,
    filter_generation_readings,
    filter_intensity_readings,
    filter_regional_intensity_readings,
    parse_generation,
    parse_intensity,
    parse_regional_intensity,
)

SAMPLE_PAYLOAD = {
    "data": [
        {
            "from": "2026-01-20T12:00Z",
            "to": "2026-01-20T12:30Z",
            "intensity": {"forecast": 200, "actual": 187, "index": "moderate"},
        }
    ]
}


def test_parse_intensity_reads_a_row() -> None:
    """Parse single intensity reading from payload."""
    readings = parse_intensity(SAMPLE_PAYLOAD)
    assert len(readings) == 1
    reading = readings[0]
    assert reading.forecast == 200
    assert reading.actual == 187
    assert reading.index == "moderate"


def test_parse_intensity_handles_empty_data() -> None:
    """Return empty list for empty intensity payload."""
    assert parse_intensity({"data": []}) == []


SAMPLE_GENERATION_PAYLOAD = {
    "data": [
        {
            "from": "2026-01-20T12:00Z",
            "to": "2026-01-20T12:30Z",
            "generationmix": [
                ("coal", 5.2),
                ("gas", 38.1),
                ("wind", 35.7),
                ("nuclear", 16.4),
                ("other", 4.6),
            ],
        }
    ]
}


def test_parse_generation_reads_fuel_types() -> None:
    """Parse generation mix data with multiple fuel types."""
    readings = parse_generation(SAMPLE_GENERATION_PAYLOAD)
    assert len(readings) == 5
    fuels = {r.fuel_type: r.percentage for r in readings}
    assert fuels["coal"] == 5.2
    assert fuels["gas"] == 38.1
    assert fuels["wind"] == 35.7
    assert fuels["nuclear"] == 16.4
    assert fuels["other"] == 4.6


def test_parse_generation_handles_empty_data() -> None:
    """Return empty list for empty generation payload."""
    assert parse_generation({"data": []}) == []


SAMPLE_REGIONAL_PAYLOAD = {
    "data": [
        {
            "from": "2026-01-20T12:00Z",
            "to": "2026-01-20T12:30Z",
            "regionid": "SE",
            "intensity": {"forecast": 210, "actual": 195, "index": "moderate"},
        },
        {
            "from": "2026-01-20T12:00Z",
            "to": "2026-01-20T12:30Z",
            "regionid": "N",
            "intensity": {"forecast": 190, "actual": 175, "index": "low"},
        },
    ]
}


def test_parse_regional_intensity_reads_multiple_regions() -> None:
    """Parse regional intensity data for multiple regions."""
    readings = parse_regional_intensity(SAMPLE_REGIONAL_PAYLOAD)
    assert len(readings) == 2
    regions = {r.region_code: r for r in readings}
    assert regions["SE"].actual == 195
    assert regions["SE"].index == "moderate"
    assert regions["N"].actual == 175
    assert regions["N"].index == "low"


def test_parse_regional_intensity_handles_empty_data() -> None:
    """Return empty list for empty regional payload."""
    assert parse_regional_intensity({"data": []}) == []


def test_parse_intensity_raises_on_missing_from() -> None:
    """Raise ValueError when 'from' field is missing."""
    payload = {"data": [{"to": "2026-01-20T12:30Z", "intensity": {"forecast": 200}}]}
    with pytest.raises(
        ValueError, match="Missing required field 'from' in intensity data at index 0"
    ):
        parse_intensity(payload)


def test_parse_intensity_raises_on_missing_to() -> None:
    """Raise ValueError when 'to' field is missing."""
    payload = {"data": [{"from": "2026-01-20T12:00Z", "intensity": {"forecast": 200}}]}
    with pytest.raises(
        ValueError, match="Missing required field 'to' in intensity data at index 0"
    ):
        parse_intensity(payload)


def test_parse_generation_raises_on_missing_from() -> None:
    """Raise ValueError when 'from' field is missing in generation data."""
    payload = {"data": [{"to": "2026-01-20T12:30Z", "generationmix": [("coal", 5.2)]}]}
    with pytest.raises(
        ValueError, match="Missing required field 'from' in generation data at index 0"
    ):
        parse_generation(payload)


def test_parse_generation_raises_on_missing_to() -> None:
    """Raise ValueError when 'to' field is missing in generation data."""
    payload = {"data": [{"from": "2026-01-20T12:00Z", "generationmix": [("coal", 5.2)]}]}
    with pytest.raises(
        ValueError, match="Missing required field 'to' in generation data at index 0"
    ):
        parse_generation(payload)


def test_parse_regional_intensity_raises_on_missing_from() -> None:
    """Raise ValueError when 'from' field is missing in regional data."""
    payload = {"data": [{"to": "2026-01-20T12:30Z", "regionid": "SE", "intensity": {}}]}
    with pytest.raises(
        ValueError, match="Missing required field 'from' in regional data at index 0"
    ):
        parse_regional_intensity(payload)


def test_parse_regional_intensity_raises_on_missing_regionid() -> None:
    """Raise ValueError when 'regionid' field is missing."""
    payload = {
        "data": [
            {
                "from": "2026-01-20T12:00Z",
                "to": "2026-01-20T12:30Z",
                "intensity": {"forecast": 200},
            }
        ]
    }
    with pytest.raises(
        ValueError, match="Missing required field 'regionid' in regional data at index 0"
    ):
        parse_regional_intensity(payload)


def test_parse_intensity_rejects_invalid_index() -> None:
    """Reject intensity reading with invalid index value."""
    payload = {
        "data": [
            {
                "from": "2026-01-20T12:00Z",
                "to": "2026-01-20T12:30Z",
                "intensity": {"forecast": 200, "actual": 187, "index": "invalid_index"},
            }
        ]
    }
    with pytest.raises(ValueError):
        parse_intensity(payload)


def test_parse_regional_intensity_rejects_invalid_index() -> None:
    """Reject regional intensity reading with invalid index value."""
    payload = {
        "data": [
            {
                "from": "2026-01-20T12:00Z",
                "to": "2026-01-20T12:30Z",
                "regionid": "SE",
                "intensity": {"forecast": 210, "actual": 195, "index": "invalid_index"},
            }
        ]
    }
    with pytest.raises(ValueError):
        parse_regional_intensity(payload)


@patch("carbon_elt.extract._get_http_client")
def test_fetch_with_retry_succeeds_on_first_try(mock_get_client: MagicMock) -> None:
    """Fetch succeeds immediately on first request."""
    mock_response = MagicMock()
    mock_response.json.return_value = {"data": []}
    mock_client = MagicMock()
    mock_client.get.return_value = mock_response
    mock_get_client.return_value = mock_client

    response = _fetch_with_retry("http://example.com", timeout=5.0)
    assert response == mock_response
    assert mock_client.get.call_count == 1


@patch("carbon_elt.extract.time.sleep")
@patch("carbon_elt.extract._get_http_client")
def test_fetch_with_retry_succeeds_after_timeout(
    mock_get_client: MagicMock, mock_sleep: MagicMock
) -> None:
    """Fetch succeeds after retrying on timeout."""
    mock_response = MagicMock()
    mock_client = MagicMock()
    mock_client.get.side_effect = [
        httpx.TimeoutException("timeout"),
        httpx.TimeoutException("timeout"),
        mock_response,
    ]
    mock_get_client.return_value = mock_client

    response = _fetch_with_retry("http://example.com", timeout=5.0, max_retries=3)
    assert response == mock_response
    assert mock_client.get.call_count == 3
    assert mock_sleep.call_count == 2


@patch("carbon_elt.extract._get_http_client")
def test_fetch_with_retry_fails_after_max_retries(mock_get_client: MagicMock) -> None:
    """Raise error after exhausting retry attempts."""
    mock_client = MagicMock()
    mock_client.get.side_effect = httpx.TimeoutException("timeout")
    mock_get_client.return_value = mock_client

    with pytest.raises(httpx.TimeoutException):
        _fetch_with_retry("http://example.com", timeout=5.0, max_retries=2)

    assert mock_client.get.call_count == 2


@patch("carbon_elt.extract._get_http_client")
def test_fetch_with_retry_raises_immediately_on_client_error(
    mock_get_client: MagicMock,
) -> None:
    """Raise immediately on 4xx/5xx client errors without retrying."""
    response = MagicMock()
    response.status_code = 404
    mock_client = MagicMock()
    mock_client.get.side_effect = httpx.HTTPStatusError(
        "not found", request=MagicMock(), response=response
    )
    mock_get_client.return_value = mock_client

    with pytest.raises(httpx.HTTPStatusError):
        _fetch_with_retry("http://example.com", timeout=5.0)

    assert mock_client.get.call_count == 1


def test_filter_intensity_readings_includes_all_without_min_timestamp() -> None:
    """Filter with no min_timestamp returns all readings."""
    readings = parse_intensity(SAMPLE_PAYLOAD)
    filtered = filter_intensity_readings(readings)
    assert len(filtered) == len(readings)


def test_filter_intensity_readings_excludes_older_readings() -> None:
    """Filter excludes readings before the min_timestamp."""
    readings = parse_intensity(SAMPLE_PAYLOAD)
    min_time = datetime(2026, 1, 20, 12, 30, 0, tzinfo=UTC)
    filtered = filter_intensity_readings(readings, min_time)
    assert len(filtered) == 0


def test_filter_generation_readings_includes_matching_records() -> None:
    """Filter generation readings by minimum timestamp."""
    readings = parse_generation(SAMPLE_GENERATION_PAYLOAD)
    min_time = datetime(2026, 1, 20, 12, 0, 0, tzinfo=UTC)
    filtered = filter_generation_readings(readings, min_time)
    assert len(filtered) == len(readings)


def test_filter_regional_intensity_readings_includes_matching_records() -> None:
    """Filter regional intensity readings by minimum timestamp."""
    readings = parse_regional_intensity(SAMPLE_REGIONAL_PAYLOAD)
    min_time = datetime(2026, 1, 20, 11, 0, 0, tzinfo=UTC)
    filtered = filter_regional_intensity_readings(readings, min_time)
    assert len(filtered) == len(readings)


def test_cleanup_http_client_resets_client() -> None:
    """Verify cleanup function closes and resets the HTTP client."""
    import carbon_elt.extract as extract_module
    from carbon_elt.extract import _cleanup_http_client

    extract_module._http_client = MagicMock()
    _cleanup_http_client()
    assert extract_module._http_client is None
