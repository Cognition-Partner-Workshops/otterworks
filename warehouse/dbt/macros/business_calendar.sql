{% macro business_day() %}
  {% if not execute %}
    {{ return(modules.datetime.date(2000, 1, 1)) }}
  {% endif %}
  {% set raw = var('business_date', none) %}
  {% if raw is none %}
    {{ exceptions.raise_compiler_error("business_date is required, e.g. --vars '{business_date: \"20261109\"}'") }}
  {% endif %}
  {% set raw = raw | string %}
  {% if raw | length != 8 or not raw.isdigit() %}
    {{ exceptions.raise_compiler_error("business_date must be YYYYMMDD, got " ~ raw) }}
  {% endif %}
  {{ return(modules.datetime.datetime.strptime(raw, '%Y%m%d').date()) }}
{% endmacro %}

{% macro sql_date(value) %}date '{{ value.isoformat() }}'{% endmacro %}

{% macro business_date() %}{{ sql_date(business_day()) }}{% endmacro %}

{% macro month_start() %}{{ sql_date(business_day().replace(day=1)) }}{% endmacro %}

{% macro month_end() %}
  {%- set first = business_day().replace(day=1) -%}
  {{ sql_date((first + modules.datetime.timedelta(days=32)).replace(day=1)) }}
{%- endmacro %}

{% macro prior_period_start() %}
  {%- set first = business_day().replace(day=1) -%}
  {{ sql_date((first - modules.datetime.timedelta(days=1)).replace(day=1)) }}
{%- endmacro %}

{% macro prior_period_end() %}
  {%- set first = business_day().replace(day=1) -%}
  {{ sql_date(first - modules.datetime.timedelta(days=1)) }}
{%- endmacro %}

{# yyyymm prefix used in journal line ids. #}
{% macro business_month_key() %}{{ business_day().strftime('%Y%m') }}::bigint{% endmacro %}

{% macro open_ended() %}date '9999-12-31'{% endmacro %}
