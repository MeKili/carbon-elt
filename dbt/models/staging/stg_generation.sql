{{
  config(
    materialized='view',
    doc = 'Staging view of generation mix data. Provides consistent ordering and a single '
          'source of truth for downstream analytics models.'
  )
}}

-- Minimal transformation: primarily ensures consistent ordering and row stability
-- for downstream aggregations. Fuel type is deterministic, no deduplication needed.
select
    valid_from,
    valid_to,
    fuel_type,
    percentage
from {{ source('raw', 'raw_generation') }}
order by valid_from, fuel_type
