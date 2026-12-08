select
    event_id,
    actor_user_id,
    document_id,
    customer_id,
    event_ts,
    cast(event_type as character(12)) {{ nocase() }} as event_type,
    cast(details as character varying(160)) as details
from {{ source('landing', 'audit_event') }}
