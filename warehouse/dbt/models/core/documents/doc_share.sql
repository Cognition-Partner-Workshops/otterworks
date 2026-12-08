select
    share_id,
    document_id,
    user_id,
    cast(access_level as character(12)) {{ nocase() }} as access_level,
    shared_dt
from {{ source('landing', 'doc_share') }}
