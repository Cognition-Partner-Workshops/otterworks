-- Landed lines plus the generated storage (10_storage_monthly), subscription and adjustment
-- lines (P_MONTHLY_INVOICE). Generated descriptions replace any landed rows that carry them.
with loaded as (
    select invoice_line_id, invoice_id, line_no,
        cast(description as character varying(120)) as description,
        quantity, unit_price, line_amount
    from {{ source('landing', 'invoice_line') }}
),

billable_invoice as (
    select h.invoice_id, p.monthly_fee
    from {{ ref('invoice_hdr_loaded') }} as h
    join {{ ref('subscription') }} as s on h.subscription_id = s.subscription_id
    join {{ ref('plan_catalog') }} as p on {{ td_text('s.plan_code') }} = {{ td_text('p.plan_code') }}
    where h.invoice_dt <= {{ business_date() }}
),

storage_lines as (
    select
        11000000000 + u.customer_id as invoice_line_id,
        i.invoice_id,
        900 as line_no,
        cast('Monthly storage' as character varying(120)) as description,
        1 as quantity,
        cast(cast(u.units as decimal(20, 4)) / 1073741824 * 0.25 as numeric(14, 2)) as unit_price,
        cast(cast(u.units as decimal(20, 4)) / 1073741824 * 0.25 as numeric(14, 2)) as line_amount
    from {{ ref('usage_daily') }} as u
    join (
        select customer_id, min(invoice_id) as invoice_id
        from {{ ref('invoice_hdr_loaded') }}
        group by customer_id
    ) as i on u.customer_id = i.customer_id
    where {{ td_text('u.usage_type') }} = 'STORAGE'
),

subscription_lines as (
    select 300000000000 + invoice_id, invoice_id, 100,
        cast('Monthly subscription' as character varying(120)), 1, monthly_fee, monthly_fee
    from billable_invoice
),

adjustment_lines as (
    select 400000000000 + a.adjustment_id, a.invoice_id, 200,
        cast('Billing adjustment' as character varying(120)), 1, a.amount, a.amount
    from {{ ref('billing_adj') }} as a
    join billable_invoice as b on a.invoice_id = b.invoice_id
)

select * from loaded
where ({{ td_text('description') }} = 'Monthly storage') is not true
  and (description in ('Monthly subscription', 'Billing adjustment')) is not true
union all
select * from storage_lines
union all
select * from subscription_lines
union all
select * from adjustment_lines
