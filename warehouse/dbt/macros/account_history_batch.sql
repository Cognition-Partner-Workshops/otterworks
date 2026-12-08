{% macro history_batch_relation() %}{{ target.schema }}_billing.account_hist_batch{% endmacro %}

{% macro ensure_account_history_batch() %}
create schema if not exists {{ target.schema }}_billing;
create table if not exists {{ history_batch_relation() }} (business_dt date not null primary key)
{% endmacro %}

{#
  Account history may replay the latest completed business date, but never an older one.
  nightly.py checks this before loading anything; the history model checks again so a direct
  dbt invocation cannot rewrite history out of order.
#}
{% macro assert_business_date_in_order() %}
do $$
begin
  if exists (select 1 from {{ history_batch_relation() }} where business_dt > {{ business_date() }}) then
    raise exception 'account history already completed a business date later than %', {{ business_date() }};
  end if;
end $$
{% endmacro %}
