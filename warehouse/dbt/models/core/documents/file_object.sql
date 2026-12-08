select
    file_object_id,
    document_id,
    cast(object_key as character varying(160)) as object_key,
    bytes_used,
    cast(storage_class as character(12)) {{ nocase() }} as storage_class,
    created_dt
from {{ source('landing', 'file_object') }}
