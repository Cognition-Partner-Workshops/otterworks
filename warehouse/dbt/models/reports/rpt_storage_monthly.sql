-- M_STORAGE_TOTALS for the business month.
select customer_id, sum(bytes_used) as bytes_used, sum(object_count) as object_count
from {{ ref('storage_usage_daily') }}
where usage_dt >= {{ month_start() }} and usage_dt < {{ month_end() }}
group by customer_id
