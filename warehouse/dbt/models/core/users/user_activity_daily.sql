-- P_ACTIVITY_DAILY: keep landed history, replace the generated daily rows (ids >= 10000000000).
select activity_id, user_id, activity_dt, login_count, document_count
from {{ source('landing', 'user_activity_daily') }}
where (activity_id >= 10000000000) is not true

union all

select 10000000000 + user_id, user_id, {{ business_date() }}, count(*)::integer, 0
from {{ ref('login_event') }}
where cast(login_ts as date) = {{ business_date() }}
group by user_id
