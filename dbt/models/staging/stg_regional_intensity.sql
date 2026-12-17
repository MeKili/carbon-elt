{{
  config(
    materialized='view',
    doc = 'Staging view of regional carbon-intensity readings. Provides a single source of truth '
          'for regional intensity data consumed by downstream analytics models.'
  )
}}

-- Pass-through staging layer: no transformation needed as regional data is already clean.
-- Exists for consistency with other staging models and to decouple raw from mart layer.
select
    valid_from,
    valid_to,
    region_code,
    forecast,
    actual,
    index
from {{ source('raw', 'raw_regional_intensity') }}
