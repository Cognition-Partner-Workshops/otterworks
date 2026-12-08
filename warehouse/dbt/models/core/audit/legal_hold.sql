select
    hold_id,
    document_id,
    customer_id,
    start_dt,
    cast(reason_text as character varying(120)) as reason_text,
    cast(status_cd as character(12)) {{ nocase() }} as status_cd
from {{ source('landing', 'legal_hold') }}
