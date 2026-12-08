select
    cast({{ td_text('a.account_number') }} as varchar(20)) as account_number,
    {{ td_text('a.account_name') }} as account_name,
    coalesce(sum(j.debit_amount), 0) as debit_amount,
    coalesce(sum(j.credit_amount), 0) as credit_amount
from {{ ref('gl_account') }} as a
left join {{ ref('gl_journal_line') }} as j on a.gl_account_id = j.gl_account_id
group by {{ td_text('a.account_number') }}, {{ td_text('a.account_name') }}

union all

select 'TOTAL', 'All accounts', coalesce(sum(debit_amount), 0), coalesce(sum(credit_amount), 0)
from {{ ref('gl_journal_line') }}
