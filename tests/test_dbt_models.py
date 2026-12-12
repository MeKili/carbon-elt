"""Tests for dbt models and transformations."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from carbon_elt.models import IntensityReading
from carbon_elt.warehouse import RAW_TABLE, get_connection, init_schema, load_readings


def test_stg_national_intensity_deduplication() -> None:
    """Test that loading handles duplicate time-windows idempotently."""
    conn = get_connection(":memory:")
    init_schema(conn)

    base_time = datetime(2024, 1, 1, 12, 0, 0, tzinfo=UTC)
    readings = [
        IntensityReading(
            valid_from=base_time,
            valid_to=base_time + timedelta(minutes=30),
            forecast=100,
            actual=105,
            index="low",
        ),
        IntensityReading(
            valid_from=base_time,
            valid_to=base_time + timedelta(minutes=30),
            forecast=100,
            actual=105,
            index="low",
        ),
        IntensityReading(
            valid_from=base_time + timedelta(minutes=30),
            valid_to=base_time + timedelta(minutes=60),
            forecast=110,
            actual=108,
            index="moderate",
        ),
    ]
    load_readings(conn, readings)

    result = conn.execute(f"SELECT COUNT(*) FROM {RAW_TABLE}").fetchone()
    assert result and result[0] == 2, "Raw table should deduplicate by time-window"

    stg_query = """
    select
        valid_from,
        valid_to,
        forecast,
        actual,
        index
    from raw_national_intensity
    """
    stg_result = conn.execute(stg_query).fetchall()
    assert len(stg_result) == 2, "Staging should have 2 unique readings"

    conn.close()


def test_stg_national_intensity_preserves_data() -> None:
    """Test that staging model preserves all columns correctly."""
    conn = get_connection(":memory:")
    init_schema(conn)

    base_time = datetime(2024, 1, 1, 12, 0, 0, tzinfo=UTC)
    readings = [
        IntensityReading(
            valid_from=base_time,
            valid_to=base_time + timedelta(minutes=30),
            forecast=150,
            actual=160,
            index="high",
        ),
    ]
    load_readings(conn, readings)

    stg_query = """
    with deduplicated as (
        select
            valid_from,
            valid_to,
            forecast,
            actual,
            index,
            row_number() over (partition by valid_from, valid_to order by valid_from) as dedup_rank
        from raw_national_intensity
    )
    select
        valid_from,
        valid_to,
        forecast,
        actual,
        index
    from deduplicated
    where dedup_rank = 1
    """
    result = conn.execute(stg_query).fetchone()
    assert result is not None
    assert result[2] == 150, "Forecast should be preserved"
    assert result[3] == 160, "Actual should be preserved"
    assert result[4] == "high", "Index should be preserved"

    conn.close()


def test_mart_daily_intensity_aggregation() -> None:
    """Test that mart_daily_intensity correctly aggregates readings by day."""
    conn = get_connection(":memory:")
    init_schema(conn)

    base_date = datetime(2024, 1, 1, 0, 0, 0, tzinfo=UTC)
    readings = [
        IntensityReading(
            valid_from=base_date,
            valid_to=base_date + timedelta(minutes=30),
            forecast=100,
            actual=105,
            index="low",
        ),
        IntensityReading(
            valid_from=base_date + timedelta(minutes=30),
            valid_to=base_date + timedelta(hours=1),
            forecast=110,
            actual=115,
            index="moderate",
        ),
        IntensityReading(
            valid_from=base_date + timedelta(days=1),
            valid_to=base_date + timedelta(days=1, minutes=30),
            forecast=120,
            actual=125,
            index="high",
        ),
    ]
    load_readings(conn, readings)

    mart_query = """
    select
        date(valid_from) as intensity_date,
        round(avg(cast(actual as float)), 1) as avg_actual_intensity,
        round(avg(cast(forecast as float)), 1) as avg_forecast_intensity,
        count(*) as reading_count
    from raw_national_intensity
    where actual is not null
    group by date(valid_from)
    order by intensity_date
    """
    result = conn.execute(mart_query).fetchall()
    assert len(result) == 2, "Should have 2 days of data"

    day1 = result[0]
    assert day1[0] == base_date.date(), "First day should match"
    assert day1[1] == 110.0, "Average actual for day 1 should be (105+115)/2=110"
    assert day1[2] == 105.0, "Average forecast for day 1 should be (100+110)/2=105"
    assert day1[3] == 2, "Day 1 should have 2 readings"

    day2 = result[1]
    assert day2[0] == (base_date + timedelta(days=1)).date(), "Second day should match"
    assert day2[1] == 125.0, "Average actual for day 2 should be 125"
    assert day2[2] == 120.0, "Average forecast for day 2 should be 120"
    assert day2[3] == 1, "Day 2 should have 1 reading"

    conn.close()


def test_mart_index_time_share_calculation() -> None:
    """Test that mart_index_time_share correctly calculates index time distribution."""
    conn = get_connection(":memory:")
    init_schema(conn)

    base_date = datetime(2024, 1, 1, 0, 0, 0, tzinfo=UTC)
    readings = [
        IntensityReading(
            valid_from=base_date,
            valid_to=base_date + timedelta(minutes=30),
            forecast=100,
            actual=105,
            index="low",
        ),
        IntensityReading(
            valid_from=base_date + timedelta(minutes=30),
            valid_to=base_date + timedelta(hours=1),
            forecast=110,
            actual=115,
            index="low",
        ),
        IntensityReading(
            valid_from=base_date + timedelta(hours=1),
            valid_to=base_date + timedelta(hours=1, minutes=30),
            forecast=120,
            actual=125,
            index="moderate",
        ),
        IntensityReading(
            valid_from=base_date + timedelta(hours=1, minutes=30),
            valid_to=base_date + timedelta(hours=2),
            forecast=140,
            actual=145,
            index="high",
        ),
    ]
    load_readings(conn, readings)

    index_share_query = """
    select
        date(valid_from) as intensity_date,
        index,
        count(*) as reading_count,
        round(
            100.0 * count(*) / sum(count(*)) over (partition by date(valid_from)),
            1
        ) as pct_of_day
    from raw_national_intensity
    where actual is not null
    group by date(valid_from), index
    order by intensity_date desc, pct_of_day desc
    """
    result = conn.execute(index_share_query).fetchall()
    assert len(result) == 3, "Should have 3 index categories for the day"

    low_row = result[0]
    assert low_row[1] == "low", "First row should be low index (highest percentage)"
    assert low_row[2] == 2, "Low index should have 2 readings"
    assert low_row[3] == 50.0, "Low index should be 50% of the day"

    index_counts = {row[1]: (row[2], row[3]) for row in result[1:]}
    assert index_counts["moderate"] == (1, 25.0), "Moderate should have 1 reading at 25%"
    assert index_counts["high"] == (1, 25.0), "High should have 1 reading at 25%"

    conn.close()
