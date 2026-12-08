select
    export_id,
    user_id,
    customer_id,
    request_dt,
    cast(status_cd as character(12)) {{ nocase() }} as status_cd,
    row_count
from {{ source('landing', 'data_export_req') }}
