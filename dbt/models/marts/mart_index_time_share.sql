{{
  config(
    materialized='table',
    tags=['marts'],
    doc = 'Daily breakdown of time spent at each carbon intensity index level (low, moderate, '
          'high, very_high, unknown). Useful for understanding grid carbon profile by intensity band.'
  )
}}

-- Calculate daily proportion of half-hourly readings at each intensity index level.
-- Uses window function to compute percentage of day for each index category.
select
    date(valid_from) as intensity_date,
    index,
    count(*) as reading_count,
    round(100.0 * count(*) / sum(count(*)) over (partition by date(valid_from)), 1) as pct_of_day
from {{ ref('stg_national_intensity') }}
where actual is not null
group by date(valid_from), index
order by intensity_date desc, pct_of_day desc
