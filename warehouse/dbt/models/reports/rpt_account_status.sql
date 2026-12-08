-- Accounts by status and currency effective on the business date (Finance workbook feed).
select
    {{ business_date() }} as business_dt,
    {{ first_loaded(td_text('status_cd'), 'valid_from_dt, customer_id') }} as status_cd,
    {{ first_loaded(td_text('currency_cd'), 'valid_from_dt, customer_id') }} as currency_cd,
    count(*) as account_count
from {{ ref('customer_account_hist') }}
where valid_from_dt <= {{ business_date() }}
  and valid_to_dt > {{ business_date() }}
group by {{ td_text('status_cd') }}, {{ td_text('currency_cd') }}
