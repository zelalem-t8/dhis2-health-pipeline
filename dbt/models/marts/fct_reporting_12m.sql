select
    r.data_set_id,
    ds.data_set_name,
    ds.program_area,
    ds.is_active,
    r.org_unit_id,
    o.org_unit_name,
    o.level,
    o.level_name,
    coalesce(o.district_name, o.org_unit_name) as district_name,
    max(r.reporting_rate)   filter (where r.window_label = 'current_12m')  as reporting_rate,
    max(r.on_time_rate)     filter (where r.window_label = 'current_12m')  as on_time_rate,
    max(r.reporting_rate)   filter (where r.window_label = 'previous_12m') as previous_reporting_rate,
    max(r.actual_reports)   filter (where r.window_label = 'current_12m')  as actual_reports,
    max(r.expected_reports) filter (where r.window_label = 'current_12m')  as expected_reports
from {{ ref('stg_dhis2__reporting_rates_rolling') }} r
join {{ ref('dim_data_set') }} ds using (data_set_id)
join {{ ref('dim_org_unit') }} o using (org_unit_id)
group by 1, 2, 3, 4, 5, 6, 7, 8, 9
