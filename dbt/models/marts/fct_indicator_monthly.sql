-- Monthly indicator values at national, district and chiefdom level, with the
-- reporting rate of the same org unit and month so dashboards can mark incomplete data.
with rr as (
    select r.org_unit_id, r.month, r.reporting_rate
    from {{ ref('stg_dhis2__reporting_rates') }} r
    join {{ ref('stg_dhis2__data_sets') }} ds using (data_set_id)
    where ds.data_set_code = '{{ var("quality_data_set") }}'
)

select
    v.indicator_id,
    i.indicator_code,
    i.indicator_name,
    i.indicator_group,
    v.org_unit_id,
    o.org_unit_name,
    o.level,
    o.level_name,
    o.district_name,
    v.month,
    v.value,
    rr.reporting_rate,
    coalesce(rr.reporting_rate < {{ var('late_reporting_threshold') }}, true) as is_incomplete
from {{ ref('stg_dhis2__indicator_values') }} v
join {{ ref('dim_indicator') }} i using (indicator_id)
join {{ ref('dim_org_unit') }} o using (org_unit_id)
left join rr on rr.org_unit_id = v.org_unit_id and rr.month = v.month
