select
    grant_id,
    user_id,
    cast(role_cd as character(12)) {{ nocase() }} as role_cd,
    granted_dt
from {{ source('landing', 'role_grant') }}
