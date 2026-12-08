-- P_DAILY_SUMMARY: keep landed history, replace the generated daily rows (ids >= 10000000000).
select summary_id, summary_dt, customer_id, event_count, export_count
from {{ source('landing', 'audit_daily_summary') }}
where (summary_id >= 10000000000) is not true

union all

select 10000000000 + customer_id, {{ business_date() }}, customer_id, count(*), 0
from {{ ref('audit_event') }}
where cast(event_ts as date) = {{ business_date() }}
group by customer_id
