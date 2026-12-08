-- 12_invoice_monthly: journal postings must balance debit and credit totals in every currency.
select {{ td_text('currency_cd') }} as currency_cd
from {{ ref('gl_journal_line') }}
group by {{ td_text('currency_cd') }}
having sum(debit_amount) <> sum(credit_amount)
