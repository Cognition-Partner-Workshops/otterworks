select
    user_id,
    cast(display_name as character varying(60)) as display_name,
    cast(email as character varying(120)) as email,
    cast(status_cd as character(12)) {{ nocase() }} as status_cd,
    created_dt
from {{ source('landing', 'app_user') }}
