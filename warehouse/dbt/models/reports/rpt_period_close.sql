-- Totals by currency for the invoices closed in the prior period.
select
    {{ first_loaded(td_text('currency_cd'), '_load_seq') }} as currency_cd,
    count(*) as invoice_count,
    sum(total_amount) as total_amount
from {{ ref('invoice_hdr') }}
where bill_dt between {{ prior_period_start() }} and {{ prior_period_end() }}
group by {{ td_text('currency_cd') }}
