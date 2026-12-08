select
    alert_id,
    actor_user_id,
    document_id,
    alert_ts,
    cast(severity_cd as character(12)) {{ nocase() }} as severity_cd,
    cast(status_cd as character(12)) {{ nocase() }} as status_cd
from {{ source('landing', 'security_alert') }}
