with activity as (
    select r.data_set_id, sum(r.actual_reports) as reports_12m
    from {{ ref('stg_dhis2__reporting_rates_rolling') }} r
    join {{ ref('stg_dhis2__org_units') }} o using (org_unit_id)
    where o.level = 1 and r.window_label = 'current_12m'
    group by r.data_set_id
)

select
    ds.data_set_id,
    ds.data_set_name,
    ds.period_type,
    coalesce(p.program_area, 'Other') as program_area,
    coalesce(a.reports_12m, 0) > 0    as is_active,
    a.data_set_id is not null         as reporting_tracked
from {{ ref('stg_dhis2__data_sets') }} ds
left join {{ ref('data_set_programs') }} p using (data_set_id)
left join activity a using (data_set_id)
