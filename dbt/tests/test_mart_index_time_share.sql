-- Validate that mart_index_time_share has valid percentages that sum per day
with pct_validation as (
    select
        intensity_date,
        sum(pct_of_day) as total_pct,
        count(*) as index_count
    from {{ ref('mart_index_time_share') }}
    group by intensity_date
)
select *
from pct_validation
where total_pct not between 99 and 101 or index_count < 1
