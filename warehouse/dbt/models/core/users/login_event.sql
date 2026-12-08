select
    login_id,
    user_id,
    login_ts,
    cast(result_cd as character(12)) {{ nocase() }} as result_cd,
    cast(client_type as character(12)) {{ nocase() }} as client_type
from {{ source('landing', 'login_event') }}
