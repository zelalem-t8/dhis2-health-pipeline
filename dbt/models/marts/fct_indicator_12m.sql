-- One row per indicator and org unit: last 12 months vs the 12 before, and vs national.
with r as (
    select
        indicator_id,
        org_unit_id,
        max(value) filter (where window_label = 'current_12m')  as current_value,
        max(value) filter (where window_label = 'previous_12m') as previous_value
    from {{ ref('stg_dhis2__indicator_values_rolling') }}
    group by indicator_id, org_unit_id
),

national as (
    select r.indicator_id, r.current_value as national_value
    from r join {{ ref('dim_org_unit') }} o using (org_unit_id)
    where o.level = 1
)

select
    r.indicator_id,
    i.indicator_name,
    i.program_area,
    i.unit,
    i.higher_is_better,
    r.org_unit_id,
    o.org_unit_name,
    o.level,
    o.level_name,
    coalesce(o.district_name, o.org_unit_name) as district_name,
    r.current_value,
    r.previous_value,
    r.current_value - r.previous_value as change,
    case when r.previous_value <> 0
         then round(100 * (r.current_value - r.previous_value) / abs(r.previous_value), 1) end as change_pct,
    n.national_value,
    r.current_value - n.national_value as diff_vs_national,
    case when n.national_value <> 0
         then round(100 * (r.current_value - n.national_value) / abs(n.national_value), 1) end as diff_vs_national_pct,
    rank() over (partition by r.indicator_id, o.level order by r.current_value desc nulls last) as rank_in_level
from r
join {{ ref('dim_indicator') }} i using (indicator_id)
join {{ ref('dim_org_unit') }} o using (org_unit_id)
left join national n using (indicator_id)
