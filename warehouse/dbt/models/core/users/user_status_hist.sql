select
    status_history_id,
    user_id,
    cast(status_cd as character(12)) {{ nocase() }} as status_cd,
    valid_from,
    valid_to
from {{ source('landing', 'user_status_hist') }}
