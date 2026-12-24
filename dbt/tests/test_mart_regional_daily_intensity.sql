-- Validate that mart_regional_daily_intensity contains valid aggregates per region
select *
from {{ ref('mart_regional_daily_intensity') }}
where
    avg_actual_intensity is null
    or avg_forecast_intensity is null
    or reading_count < 1
    or region_code is null
    or avg_actual_intensity < 0
    or avg_actual_intensity > 1000
