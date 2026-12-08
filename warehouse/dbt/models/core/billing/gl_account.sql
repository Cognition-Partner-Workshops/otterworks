select
    gl_account_id,
    cast(account_number as character(4)) {{ nocase() }} as account_number,
    cast(account_name as character varying(80)) as account_name,
    cast(account_type as character(12)) {{ nocase() }} as account_type,
    cast(normal_balance as character(2)) {{ nocase() }} as normal_balance
from {{ source('landing', 'gl_account') }}
