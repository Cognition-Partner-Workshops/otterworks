select
    team_member_id,
    team_id,
    user_id,
    cast(role_cd as character(12)) {{ nocase() }} as role_cd,
    joined_dt
from {{ source('landing', 'team_member') }}
