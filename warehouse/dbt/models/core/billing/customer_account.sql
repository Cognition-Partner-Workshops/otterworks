select
    customer_id,
    owner_user_id,
    cast(account_name as character varying(100)) as account_name,
    cast(status_cd as character(12)) {{ nocase() }} as status_cd,
    cast(currency_cd as character(3)) {{ nocase() }} as currency_cd,
    created_dt,
    cast(account_number as character varying(24)) as account_number,
    cast(country_cd as character(2)) {{ nocase() }} as country_cd,
    cast(region_cd as character varying(20)) as region_cd
from {{ source('landing', 'customer_account') }}
