-- SET table in the legacy schema: duplicate feed rows collapse to one.
select distinct storage_usage_id, customer_id, owner_user_id, usage_dt, bytes_used, object_count
from {{ source('landing', 'storage_usage_daily') }}
