select
    plan_id,
    cast(plan_code as character(10)) {{ nocase() }} as plan_code,
    cast(plan_name as character varying(80)) as plan_name,
    monthly_fee,
    cast(currency_cd as character(3)) {{ nocase() }} as currency_cd
from {{ source('landing', 'plan_catalog') }}
