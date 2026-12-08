select
    policy_id,
    cast(policy_name as character varying(80)) as policy_name,
    retention_days,
    effective_dt,
    cast(status_cd as character(12)) {{ nocase() }} as status_cd
from {{ source('landing', 'retention_policy') }}
