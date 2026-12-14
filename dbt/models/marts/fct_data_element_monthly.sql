-- Monthly data element totals at national and district level.
select
    v.data_element_id,
    de.data_element_name,
    de.data_element_label,
    de.aggregation_type,
    de.data_set_name,
    de.program_area,
    v.org_unit_id,
    o.org_unit_name,
    o.level,
    o.level_name,
    coalesce(o.district_name, o.org_unit_name) as district_name,
    v.month,
    case when v.month >= (date_trunc('month', current_date) - interval '12 months')::date
         then 'current_12m' else 'previous_12m' end as window_label,
    v.value
from {{ ref('stg_dhis2__data_element_values') }} v
join {{ ref('dim_data_element') }} de using (data_element_id)
join {{ ref('dim_org_unit') }} o using (org_unit_id)
