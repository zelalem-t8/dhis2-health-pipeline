-- Monthly indicator values (national, district, chiefdom) with the same month a year earlier.
with v as (
    select * from {{ ref('stg_dhis2__indicator_values') }}
)

select
    v.indicator_id,
    i.indicator_name,
    i.program_area,
    i.unit,
    v.org_unit_id,
    o.org_unit_name,
    o.level,
    o.level_name,
    coalesce(o.district_name, o.org_unit_name) as district_name,
    v.month,
    case when v.month >= (date_trunc('month', current_date) - interval '12 months')::date
         then 'current_12m' else 'previous_12m' end as window_label,
    v.value,
    ly.value                                       as value_last_year,
    v.value - ly.value                             as change_vs_last_year
from v
join {{ ref('dim_indicator') }} i using (indicator_id)
join {{ ref('dim_org_unit') }} o using (org_unit_id)
left join v ly
  on ly.indicator_id = v.indicator_id
 and ly.org_unit_id = v.org_unit_id
 and ly.month = (v.month - interval '1 year')::date
