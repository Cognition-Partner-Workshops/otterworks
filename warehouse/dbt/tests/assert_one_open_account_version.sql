-- Type 2 history: at most one open version per customer, and no inverted intervals.
select customer_id
from {{ ref('customer_account_hist') }}
group by customer_id
having count(*) filter (where valid_to_dt = {{ open_ended() }}) > 1
    or count(*) filter (where valid_to_dt <= valid_from_dt) > 0
