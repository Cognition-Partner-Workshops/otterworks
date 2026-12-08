-- 13_period_close: derive period metadata for every invoice and close last month's invoices.
select
    _load_seq,
    invoice_id,
    customer_id,
    subscription_id,
    invoice_dt,
    bill_dt,
    period_start_dt,
    currency_cd,
    total_amount,
    invoice_number,
    tax_rate_id,
    subtotal_amount,
    tax_amount,
    cast(to_char(invoice_dt, 'YYYY-MM') as character(7)) {{ nocase() }} as invoice_period,
    {{ td_date_int('period_start_dt') }} + 19000000 as period_key,
    invoice_dt - 1 as prior_period_end_dt,
    ({{ td_date_int('invoice_dt') }} / 100) % 100 as invoice_month,
    case when bill_dt between {{ prior_period_start() }} and {{ prior_period_end() }}
         then cast('Y' as character(1)) {{ nocase() }}
         else period_closed_cd end as period_closed_cd,
    currency_control_total
from {{ ref('invoice_hdr_billed') }}
