select
    subscription_id,
    customer_id,
    cast(plan_code as character varying(10)) {{ nocase() }} as plan_code,
    start_dt,
    end_dt,
    cast(status_cd as character(12)) {{ nocase() }} as status_cd
from {{ source('landing', 'subscription') }}
