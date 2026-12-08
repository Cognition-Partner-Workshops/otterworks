select
    payment_id,
    invoice_id,
    customer_id,
    payment_dt,
    amount,
    cast(method_cd as character(12)) {{ nocase() }} as method_cd,
    cast(payment_reference as character varying(32)) as payment_reference
from {{ source('landing', 'payment') }}
