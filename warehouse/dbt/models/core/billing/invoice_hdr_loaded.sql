-- INVOICE_HDR as loaded from the feed, before monthly billing and period close.
select
    _load_seq,
    invoice_id,
    customer_id,
    subscription_id,
    invoice_dt,
    bill_dt,
    period_start_dt,
    cast(currency_cd as character(3)) {{ nocase() }} as currency_cd,
    total_amount,
    cast(invoice_number as character varying(32)) as invoice_number,
    tax_rate_id,
    subtotal_amount,
    tax_amount,
    cast(invoice_period as character(7)) {{ nocase() }} as invoice_period,
    period_key,
    prior_period_end_dt,
    invoice_month,
    cast(period_closed_cd as character(1)) {{ nocase() }} as period_closed_cd,
    currency_control_total
from {{ source('landing', 'invoice_hdr') }}
