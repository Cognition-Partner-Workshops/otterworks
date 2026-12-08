select
    comment_id,
    document_id,
    user_id,
    cast(comment_text as character varying(160)) as comment_text,
    created_ts
from {{ source('landing', 'doc_comment') }}
