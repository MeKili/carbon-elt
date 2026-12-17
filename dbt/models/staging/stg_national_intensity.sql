{{
  config(
    tags=['staging'],
    doc = 'Staging layer for national carbon-intensity readings. Removes duplicate half-hourly '
          'windows (keeping first occurrence) and prepares data for downstream transformations.'
  )
}}

-- Remove duplicates by keeping only the first occurrence of each time window.
-- Uses row_number() window function; duplicates can occur during reloads.
with deduplicated as (
    select
        valid_from,
        valid_to,
        forecast,
        actual,
        index,
        row_number() over (partition by valid_from, valid_to order by valid_from) as dedup_rank
    from {{ source('raw', 'raw_national_intensity') }}
)

select
    valid_from,
    valid_to,
    forecast,
    actual,
    index
from deduplicated
where dedup_rank = 1
