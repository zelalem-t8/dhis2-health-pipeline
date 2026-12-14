-- One row per district with the profile indicators as columns (bubble and radar charts).
{%- set profile = var('district_profile_indicators') %}
select
    f.org_unit_id,
    f.org_unit_name as district_name,
    {%- for name, indicator_id in profile.items() %}
    max(f.current_value) filter (where f.indicator_id = '{{ indicator_id }}') as {{ name }},
    {%- endfor %}
    (select round(avg(r.reporting_rate), 1)
       from {{ ref('fct_reporting_12m') }} r
      where r.org_unit_id = f.org_unit_id and r.is_active) as avg_reporting_rate
from {{ ref('fct_indicator_12m') }} f
where f.level = 2
group by f.org_unit_id, f.org_unit_name
