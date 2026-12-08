{#
  Type 2 account history, built from the account feed before the Type 1 reload.
  VALID_FROM_DT is inclusive, VALID_TO_DT exclusive, 9999-12-31 marks the open version.
  A change of status or currency closes the open version and opens a new one; a customer
  missing from the feed is not a closure. Replaying the latest business date first undoes
  that date; an older date is rejected.
#}
{{ config(
    materialized='incremental',
    incremental_strategy='delete+insert',
    unique_key=['customer_id', 'valid_from_dt'],
    full_refresh=false,
    pre_hook=[
        "{{ assert_business_date_in_order() }}",
        "{% if is_incremental() %}delete from {{ this }} where valid_from_dt = {{ business_date() }}{% endif %}",
        "{% if is_incremental() %}update {{ this }} set valid_to_dt = {{ open_ended() }} where valid_to_dt = {{ business_date() }}{% endif %}"
    ],
    post_hook="insert into {{ history_batch_relation() }} (business_dt) select {{ business_date() }} where not exists (select 1 from {{ history_batch_relation() }} where business_dt = {{ business_date() }})"
) }}

with feed as (
    select customer_id, status_cd, currency_cd
    from {{ source('landing', 'customer_account') }}
),

{% if is_incremental() %}
open_version as (
    select customer_id, valid_from_dt, status_cd, currency_cd
    from {{ this }}
    where valid_to_dt = {{ open_ended() }}
),

changed as (
    select d.customer_id, d.valid_from_dt, d.status_cd, d.currency_cd
    from open_version as d
    join feed as a on a.customer_id = d.customer_id
    where {{ td_text('a.status_cd') }} <> {{ td_text('d.status_cd') }}
       or (a.status_cd is null and d.status_cd is not null)
       or (a.status_cd is not null and d.status_cd is null)
       or {{ td_text('a.currency_cd') }} <> {{ td_text('d.currency_cd') }}
       or (a.currency_cd is null and d.currency_cd is not null)
       or (a.currency_cd is not null and d.currency_cd is null)
),

unchanged as (
    select o.customer_id
    from open_version as o
    where not exists (
        select 1 from changed as c
        where c.customer_id = o.customer_id and c.valid_from_dt = o.valid_from_dt
    )
),

closed as (
    select customer_id, valid_from_dt, {{ business_date() }} as valid_to_dt, status_cd, currency_cd
    from changed
),
{% endif %}

opened as (
    select
        a.customer_id,
        {{ business_date() }} as valid_from_dt,
        {{ open_ended() }} as valid_to_dt,
        cast(a.status_cd as character(12)) {{ nocase() }} as status_cd,
        cast(a.currency_cd as character(3)) {{ nocase() }} as currency_cd
    from feed as a
    {% if is_incremental() %}
    where not exists (select 1 from unchanged as u where u.customer_id = a.customer_id)
    {% endif %}
)

{% if is_incremental() %}
select * from closed
union all
{% endif %}
select * from opened
