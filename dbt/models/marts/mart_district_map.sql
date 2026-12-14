-- District boundaries with every indicator's 12-month value, for the map.
select
    o.org_unit_name as district_name,
    o.boundary,
    f.indicator_name,
    f.program_area,
    f.unit,
    f.current_value,
    f.diff_vs_national
from {{ ref('dim_org_unit') }} o
join {{ ref('fct_indicator_12m') }} f using (org_unit_id)
where o.level = 2 and o.boundary is not null
