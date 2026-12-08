-- M_CURRENCY_TOTALS after P_MONTHLY_INVOICE.
select
    {{ first_loaded(td_text('currency_cd'), '_load_seq') }} as currency_cd,
    count(*) as invoice_count,
    sum(total_amount) as total_amount
from {{ ref('invoice_hdr_billed') }}
group by {{ td_text('currency_cd') }}
