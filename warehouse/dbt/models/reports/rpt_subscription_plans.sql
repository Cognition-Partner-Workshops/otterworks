-- M_SUBSCRIPTION_PLANS
select s.subscription_id, s.customer_id, s.plan_code, p.monthly_fee
from {{ ref('subscription') }} as s
join {{ ref('plan_catalog') }} as p on {{ td_text('s.plan_code') }} = {{ td_text('p.plan_code') }}
