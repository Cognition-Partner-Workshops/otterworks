select
    profile_id,
    user_id,
    cast(title as character varying(60)) as title,
    cast(country_cd as character(2)) {{ nocase() }} as country_cd,
    cast(timezone as character varying(40)) as timezone
from {{ source('landing', 'user_profile') }}
