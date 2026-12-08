select
    adjustment_id,
    customer_id,
    invoice_id,
    adjustment_dt,
    amount,
    cast(reason_cd as character(12)) {{ nocase() }} as reason_cd
from {{ source('landing', 'billing_adj') }}
