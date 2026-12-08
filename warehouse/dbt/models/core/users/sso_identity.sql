select
    identity_id,
    user_id,
    cast(provider_cd as character(12)) {{ nocase() }} as provider_cd,
    cast(subject_id as character varying(100)) as subject_id,
    created_dt
from {{ source('landing', 'sso_identity') }}
