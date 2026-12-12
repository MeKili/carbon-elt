{{ config(
    materialized='table',
    tags=['marts']
) }}

select
    date(valid_from) as intensity_date,
    index,
    count(*) as reading_count,
    round(100.0 * count(*) / sum(count(*)) over (partition by date(valid_from)), 1) as pct_of_day
from {{ ref('stg_national_intensity') }}
where actual is not null
group by date(valid_from), index
order by intensity_date desc, pct_of_day desc
