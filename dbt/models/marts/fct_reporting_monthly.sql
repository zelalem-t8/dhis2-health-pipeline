select
    r.data_set_id,
    ds.data_set_name,
    ds.program_area,
    ds.period_type,
    ds.is_active,
    r.org_unit_id,
    o.org_unit_name,
    o.level,
    o.level_name,
    coalesce(o.district_name, o.org_unit_name) as district_name,
    r.month,
    r.reporting_rate,
    r.on_time_rate,
    r.actual_reports,
    r.expected_reports
from {{ ref('stg_dhis2__reporting_rates') }} r
join {{ ref('dim_data_set') }} ds using (data_set_id)
join {{ ref('dim_org_unit') }} o using (org_unit_id)
