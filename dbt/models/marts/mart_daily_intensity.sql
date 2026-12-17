{{
  config(
    materialized='table',
    tags=['marts'],
    doc = 'Daily aggregate of national carbon intensity readings. Averages forecasted and actual '
          'values across all half-hourly intervals in each day.'
  )
}}

-- Aggregate half-hourly intensity readings to daily averages.
-- Only includes records with actual intensity values to ensure data quality.
-- Results ordered by most recent date first for typical query patterns.
select
    date(valid_from) as intensity_date,
    round(avg(cast(actual as float)), 1) as avg_actual_intensity,
    round(avg(cast(forecast as float)), 1) as avg_forecast_intensity,
    count(*) as reading_count
from {{ ref('stg_national_intensity') }}
where actual is not null
group by date(valid_from)
order by intensity_date desc
