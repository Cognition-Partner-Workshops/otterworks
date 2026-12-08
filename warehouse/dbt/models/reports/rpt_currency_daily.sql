-- M_CURRENCY_TOTALS as of the core load, before monthly billing.
select
    {{ first_loaded(td_text('currency_cd'), '_load_seq') }} as currency_cd,
    count(*) as invoice_count,
    sum(total_amount) as total_amount
from {{ ref('invoice_hdr_loaded') }}
group by {{ td_text('currency_cd') }}
