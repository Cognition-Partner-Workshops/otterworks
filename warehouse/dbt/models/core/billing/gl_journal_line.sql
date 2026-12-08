{#
  Journal lines accumulate across nightly runs. Each run reposts the whole business month:
  lines dated in the month are deleted, then monthly invoice and credit-note postings are
  inserted. Landed history is only added for posting dates the table does not have yet.
#}
{{ config(
    materialized='incremental',
    incremental_strategy='append',
    full_refresh=false,
    pre_hook="{% if is_incremental() %}delete from {{ this }} where posting_dt >= {{ month_start() }} and posting_dt < {{ month_end() }}{% endif %}"
) }}

with currencies as (
    select {{ first_loaded(td_text('currency_cd'), '_load_seq') }} as currency_cd
    from {{ ref('invoice_hdr_billed') }}
    group by {{ td_text('currency_cd') }}
),

landed_history as (
    select journal_line_id, invoice_id, credit_note_id, gl_account_id, posting_dt,
        cast(currency_cd as character(3)) {{ nocase() }} as currency_cd,
        debit_amount, credit_amount,
        cast(description as character varying(120)) as description
    from {{ source('landing', 'gl_journal_line') }} as s
    where (posting_dt >= {{ month_start() }} and posting_dt < {{ month_end() }}) is not true
    {% if is_incremental() %}
      and not exists (select 1 from {{ this }} as j where j.posting_dt = s.posting_dt)
    {% endif %}
),

invoice_amounts as (
    select h.invoice_id, a.line_no, a.gl_account_id, c.currency_cd,
        case when a.gl_account_id = 1200 then h.total_amount
             when a.gl_account_id = 4000 then -p.monthly_fee
             when a.gl_account_id = 4100 then -(h.subtotal_amount - p.monthly_fee)
             else -h.tax_amount end as signed_amount
    from {{ ref('invoice_hdr_billed') }} as h
    join {{ ref('subscription') }} as s on h.subscription_id = s.subscription_id
    join {{ ref('plan_catalog') }} as p on {{ td_text('s.plan_code') }} = {{ td_text('p.plan_code') }}
    join currencies as c on {{ td_text('h.currency_cd') }} = c.currency_cd {{ nocase() }}
    cross join (
        select 1 as line_no, 1200 as gl_account_id
        union all select 2, 4000
        union all select 3, 4100
        union all select 4, 2200
    ) as a
    where h.invoice_dt <= {{ business_date() }}
),

credit_amounts as (
    select h.invoice_id, cr.credit_note_id, a.line_no, a.gl_account_id, c.currency_cd,
        case when a.gl_account_id = 1200 then -cr.amount
             when a.gl_account_id = 4100 then round(cr.amount / (1 + t.rate), 2)
             else cr.amount - round(cr.amount / (1 + t.rate), 2) end as signed_amount
    from {{ ref('credit_note') }} as cr
    join {{ ref('invoice_hdr_billed') }} as h on cr.invoice_id = h.invoice_id
    join {{ ref('subscription') }} as s on h.subscription_id = s.subscription_id
    join {{ ref('plan_catalog') }} as p on {{ td_text('s.plan_code') }} = {{ td_text('p.plan_code') }}
    join {{ ref('tax_rate') }} as t on h.tax_rate_id = t.tax_rate_id
    join currencies as c on {{ td_text('h.currency_cd') }} = c.currency_cd {{ nocase() }}
    cross join (
        select 1 as line_no, 1200 as gl_account_id
        union all select 2, 4100
        union all select 3, 2200
    ) as a
    where h.invoice_dt <= {{ business_date() }}
      and cr.credit_dt <= {{ business_date() }}
),

postings as (
    select
        {{ business_month_key() }} * 1000000000000 + invoice_id * 10 + line_no as journal_line_id,
        invoice_id,
        cast(null as bigint) as credit_note_id,
        gl_account_id,
        signed_amount,
        currency_cd,
        'Monthly invoice posting' as description
    from invoice_amounts
    union all
    select
        {{ business_month_key() }} * 1000000000000 + 500000000000 + credit_note_id * 10 + line_no,
        invoice_id,
        credit_note_id,
        gl_account_id,
        signed_amount,
        currency_cd,
        'Credit note reversal'
    from credit_amounts
)

select * from landed_history
union all
select
    journal_line_id,
    invoice_id,
    credit_note_id,
    gl_account_id,
    {{ business_date() }},
    cast(currency_cd as character(3)) {{ nocase() }},
    cast(case when signed_amount >= 0 then signed_amount else 0 end as numeric(14, 2)),
    cast(case when signed_amount < 0 then -signed_amount else 0 end as numeric(14, 2)),
    cast(description as character varying(120))
from postings
