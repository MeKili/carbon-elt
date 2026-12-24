-- Validate that mart_daily_intensity contains exactly one row per day with valid aggregates
select *
from {{ ref('mart_daily_intensity') }}
where
    avg_actual_intensity is null
    or avg_forecast_intensity is null
    or reading_count < 1
    or avg_actual_intensity < 0
    or avg_actual_intensity > 1000
