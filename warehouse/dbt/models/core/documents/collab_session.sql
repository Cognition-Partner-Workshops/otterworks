select
    session_id,
    document_id,
    user_id,
    start_ts,
    end_ts
from {{ source('landing', 'collab_session') }}
