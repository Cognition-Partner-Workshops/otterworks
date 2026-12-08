select
    tag_id,
    document_id,
    cast(tag_name as character varying(40)) as tag_name,
    created_dt
from {{ source('landing', 'doc_tag') }}
