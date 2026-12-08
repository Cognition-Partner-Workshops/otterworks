-- Current version per document: latest VERSION_TS; ties go to the highest VERSION_NO
-- (the legacy QUALIFY leaves ties unordered).
select version_id, document_id, version_no, version_ts, file_size,
    cast(content_hash as character varying(64)) as content_hash
from (
    select v.*,
        row_number() over (partition by document_id order by version_ts desc nulls last, version_no desc nulls last, version_id desc) as version_rank
    from {{ source('landing', 'doc_version') }} as v
) as ranked
where version_rank = 1
