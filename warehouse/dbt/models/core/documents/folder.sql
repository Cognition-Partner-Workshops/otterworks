select
    folder_id,
    owner_user_id,
    customer_id,
    cast(folder_name as character varying(100)) as folder_name,
    created_dt
from {{ source('landing', 'folder') }}
