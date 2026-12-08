select
    document_id,
    folder_id,
    owner_user_id,
    customer_id,
    cast(document_name as character varying(120)) as document_name,
    created_dt,
    cast(status_cd as character(12)) {{ nocase() }} as status_cd,
    cast(file_type as character(8)) {{ nocase() }} as file_type
from {{ source('landing', 'document') }}
