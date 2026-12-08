select
    team_id,
    owner_user_id,
    cast(team_name as character varying(80)) as team_name,
    created_dt
from {{ source('landing', 'team') }}
