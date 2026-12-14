select
    ds.data_set_code,
    ds.data_set_name,
    r.org_unit_id,
    o.org_unit_name,
    o.level,
    o.level_name,
    o.district_name,
    r.month,
    r.reporting_rate,
    r.on_time_rate,
    r.actual_reports,
    r.expected_reports
from {{ ref('stg_dhis2__reporting_rates') }} r
join {{ ref('stg_dhis2__data_sets') }} ds using (data_set_id)
join {{ ref('dim_org_unit') }} o using (org_unit_id)
