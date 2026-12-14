{# DHIS2 monthly period 'YYYYMM' -> first day of the month. #}
{% macro dhis2_period_to_month(column) -%}
    to_date({{ column }} || '01', 'YYYYMMDD')
{%- endmacro %}
