select
    review_id,
    user_id,
    document_id,
    review_dt,
    cast(decision_cd as character(12)) {{ nocase() }} as decision_cd
from {{ source('landing', 'access_review') }}
