select
    tax_rate_id,
    cast(country_cd as character(2)) {{ nocase() }} as country_cd,
    cast(region_cd as character varying(20)) as region_cd,
    rate,
    effective_dt
from {{ source('landing', 'tax_rate') }}
