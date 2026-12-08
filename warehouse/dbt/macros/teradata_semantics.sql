{#
  The legacy tables declare character columns NOT CASESPECIFIC and Teradata ignores trailing
  blanks when comparing or grouping them. These macros give the dbt models the same semantics.
#}

{% macro create_nocase_collation() %}
create collation if not exists public.td_nocase (provider = icu, locale = 'und-u-ks-level2', deterministic = false)
{% endmacro %}

{% macro nocase() %}collate public.td_nocase{% endmacro %}

{# Comparison and grouping key for a character column: trailing blanks ignored, column collation kept. #}
{% macro td_text(column) %}rtrim(cast({{ column }} as text)){% endmacro %}

{# Teradata's integer form of a DATE: (year - 1900) * 10000 + month * 100 + day. #}
{% macro td_date_int(column) -%}
((extract(year from {{ column }})::int - 1900) * 10000 + extract(month from {{ column }})::int * 100 + extract(day from {{ column }})::int)
{%- endmacro %}

{#
  Grouping a NOT CASESPECIFIC column merges values that differ only by case ('USD', 'usd').
  The reported label is the first value in landing-file order, which is what the legacy chain emits.
#}
{% macro first_loaded(expression, order_by) -%}
(array_agg({{ expression }} order by {{ order_by }}))[1]
{%- endmacro %}
