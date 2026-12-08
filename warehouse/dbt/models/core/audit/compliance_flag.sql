select
    flag_id,
    customer_id,
    document_id,
    cast(flag_type as character(12)) {{ nocase() }} as flag_type,
    flag_dt,
    cast(status_cd as character(12)) {{ nocase() }} as status_cd
from {{ source('landing', 'compliance_flag') }}
