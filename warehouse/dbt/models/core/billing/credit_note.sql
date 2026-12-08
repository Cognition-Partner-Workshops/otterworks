select
    credit_note_id,
    invoice_id,
    customer_id,
    credit_dt,
    amount,
    cast(reason_cd as character(12)) {{ nocase() }} as reason_cd,
    cast(credit_number as character varying(32)) as credit_number,
    cast(reason_text as character varying(120)) as reason_text
from {{ source('landing', 'credit_note') }}
