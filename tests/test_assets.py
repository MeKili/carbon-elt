"""Tests for Dagster assets (with mocked API calls)."""

from unittest.mock import MagicMock, patch

from carbon_elt.assets import (
    carbon_elt_job,
    carbon_intensity_readings,
    data_quality_checks,
    dbt_models,
    generation_mix_readings,
    load_warehouse,
    regional_intensity_readings,
)
from carbon_elt.models import GenerationReading, IntensityReading, RegionalIntensityReading


def test_carbon_intensity_readings_asset() -> None:
    """Fetch national carbon intensity readings via asset."""
    intensity_data = [
        IntensityReading(
            valid_from="2026-01-20T12:00Z",
            valid_to="2026-01-20T12:30Z",
            forecast=200,
            actual=187,
            index="moderate",
        )
    ]
    with patch("carbon_elt.assets.fetch_national_intensity", return_value=intensity_data):
        result = carbon_intensity_readings()
        assert len(result) == 1
        assert result[0].index == "moderate"


def test_generation_mix_readings_asset() -> None:
    """Fetch generation mix data via asset."""
    generation_data = [
        GenerationReading(
            valid_from="2026-01-20T12:00Z",
            valid_to="2026-01-20T12:30Z",
            fuel_type="wind",
            percentage=35.7,
        )
    ]
    with patch("carbon_elt.assets.fetch_generation", return_value=generation_data):
        result = generation_mix_readings()
        assert len(result) == 1
        assert result[0].fuel_type == "wind"


def test_regional_intensity_readings_asset() -> None:
    """Fetch regional intensity readings via asset."""
    regional_data = [
        RegionalIntensityReading(
            valid_from="2026-01-20T12:00Z",
            valid_to="2026-01-20T12:30Z",
            region_code="SE",
            forecast=210,
            actual=195,
            index="moderate",
        )
    ]
    with patch("carbon_elt.assets.fetch_regional_intensity", return_value=regional_data):
        result = regional_intensity_readings()
        assert len(result) == 1
        assert result[0].region_code == "SE"


def test_load_warehouse_asset() -> None:
    """Load fetched data into DuckDB warehouse."""
    intensity_data = [
        IntensityReading(
            valid_from="2026-01-20T12:00Z",
            valid_to="2026-01-20T12:30Z",
            forecast=200,
            actual=187,
            index="moderate",
        )
    ]
    generation_data = [
        GenerationReading(
            valid_from="2026-01-20T12:00Z",
            valid_to="2026-01-20T12:30Z",
            fuel_type="wind",
            percentage=35.7,
        )
    ]
    regional_data = [
        RegionalIntensityReading(
            valid_from="2026-01-20T12:00Z",
            valid_to="2026-01-20T12:30Z",
            region_code="SE",
            forecast=210,
            actual=195,
            index="moderate",
        )
    ]
    mock_conn = MagicMock()
    with (
        patch("carbon_elt.assets.get_connection", return_value=mock_conn),
        patch("carbon_elt.assets.load_readings", return_value=1),
        patch("carbon_elt.assets.load_generation", return_value=1),
        patch("carbon_elt.assets.load_regional_intensity", return_value=1),
    ):
        result = load_warehouse(intensity_data, generation_data, regional_data)
        assert result["intensity"] == 1
        assert result["generation"] == 1
        assert result["regional"] == 1
        mock_conn.close.assert_called_once()


def test_dbt_models_asset() -> None:
    """Run dbt models to transform raw data."""
    load_warehouse_result = {"intensity": 10, "generation": 20, "regional": 30}
    mock_process = MagicMock()
    mock_process.returncode = 0
    mock_process.stdout = "4 of 7 models succeeded"
    mock_process.stderr = ""
    with patch("carbon_elt.assets.subprocess.run", return_value=mock_process):
        result = dbt_models(load_warehouse_result)
        assert result["status"] == "success"
        assert "succeeded" in result["output"]


def test_carbon_elt_job_definition() -> None:
    """Job definition exists and is configured correctly."""
    assert carbon_elt_job.name == "carbon_elt_pipeline"
    assert carbon_elt_job.description is not None
    assert "ELT" in carbon_elt_job.description


def test_data_quality_checks_asset() -> None:
    """Validate data quality checks after dbt models run."""
    mock_conn = MagicMock()
    mock_stats = {
        "raw_national_intensity": MagicMock(row_count=100),
        "raw_generation": MagicMock(row_count=200),
        "raw_regional_intensity": MagicMock(row_count=150),
    }
    dbt_result = {"status": "success", "output": ""}
    with (
        patch("carbon_elt.assets.get_connection", return_value=mock_conn),
        patch("carbon_elt.assets.get_all_stats", return_value=mock_stats),
        patch("carbon_elt.assets.is_data_fresh", return_value=True),
    ):
        result = data_quality_checks(dbt_result)
        assert all(result.values())
        assert len(result) == 3
        mock_conn.close.assert_called_once()
