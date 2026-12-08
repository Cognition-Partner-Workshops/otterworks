select
    invoice_id,
    invoice_dt - 1 as prior_dt,
    ({{ td_date_int('invoice_dt') }} / 100) % 100 as month_no,
    {{ td_date_int('period_start_dt') }} + 19000000 as period_key,
    cast(to_char(invoice_dt, 'YYYY-MM') as character(7)) as invoice_period,
    {{ business_date() }} as run_dt
from {{ ref('invoice_hdr') }}
