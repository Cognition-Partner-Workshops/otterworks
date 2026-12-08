-- Monthly storage usage replaces the STORAGE rows of the landed usage feed (10_storage_monthly).
with loaded as (
    select usage_id, customer_id, subscription_id, usage_dt, units,
        cast(usage_type as character(12)) {{ nocase() }} as usage_type
    from {{ source('landing', 'usage_daily') }}
),

monthly_storage as (
    select customer_id, sum(bytes_used) as bytes_used
    from {{ ref('storage_usage_daily') }}
    where usage_dt >= {{ month_start() }} and usage_dt < {{ month_end() }}
    group by customer_id
),

first_subscription as (
    select customer_id, min(subscription_id) as subscription_id
    from {{ ref('subscription') }}
    group by customer_id
)

select usage_id, customer_id, subscription_id, usage_dt, units, usage_type
from loaded
where ({{ td_text('usage_type') }} = 'STORAGE') is not true

union all

select
    10000000000 + u.customer_id,
    u.customer_id,
    s.subscription_id,
    {{ business_date() }},
    cast(u.bytes_used as bigint),
    cast('STORAGE' as character(12)) {{ nocase() }}
from monthly_storage as u
join first_subscription as s on u.customer_id = s.customer_id
