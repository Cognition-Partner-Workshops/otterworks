-- P_MONTHLY_INVOICE: recompute subtotal, tax and total for billable invoices, then the
-- per-currency control total across all invoices.
with billed as (
    select
        h.invoice_id,
        coalesce(sum(l.line_amount), 0) as subtotal_amount,
        round(coalesce(sum(l.line_amount), 0) * max(t.rate), 2) as tax_amount
    from {{ ref('invoice_hdr_loaded') }} as h
    join {{ ref('subscription') }} as s on h.subscription_id = s.subscription_id
    join {{ ref('plan_catalog') }} as p on {{ td_text('s.plan_code') }} = {{ td_text('p.plan_code') }}
    join {{ ref('tax_rate') }} as t on h.tax_rate_id = t.tax_rate_id
    left join {{ ref('invoice_line') }} as l on h.invoice_id = l.invoice_id
    where h.invoice_dt <= {{ business_date() }}
    group by h.invoice_id
),

recomputed as (
    select
        h._load_seq, h.invoice_id, h.customer_id, h.subscription_id, h.invoice_dt, h.bill_dt,
        h.period_start_dt, h.currency_cd,
        case when b.invoice_id is null then h.total_amount
             else cast(b.subtotal_amount + b.tax_amount as numeric(14, 2)) end as total_amount,
        h.invoice_number, h.tax_rate_id,
        case when b.invoice_id is null then h.subtotal_amount
             else cast(b.subtotal_amount as numeric(14, 2)) end as subtotal_amount,
        case when b.invoice_id is null then h.tax_amount
             else cast(b.tax_amount as numeric(14, 2)) end as tax_amount,
        h.invoice_period, h.period_key, h.prior_period_end_dt, h.invoice_month, h.period_closed_cd,
        h.currency_control_total
    from {{ ref('invoice_hdr_loaded') }} as h
    left join billed as b on h.invoice_id = b.invoice_id
)

select
    _load_seq, invoice_id, customer_id, subscription_id, invoice_dt, bill_dt, period_start_dt,
    currency_cd, total_amount, invoice_number, tax_rate_id, subtotal_amount, tax_amount,
    invoice_period, period_key, prior_period_end_dt, invoice_month, period_closed_cd,
    case when invoice_id is null then currency_control_total
         else cast(sum(total_amount) over (partition by currency_cd) as numeric(14, 2)) end as currency_control_total
from recomputed
