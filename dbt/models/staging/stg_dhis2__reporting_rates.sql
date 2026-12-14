-- DHIS2 returns one row per metric; pivot to one row per data set, org unit and month.
select
    data_set_id,
    org_unit_id,
    period,
    {{ dhis2_period_to_month('period') }}                                     as month,
    max(value) filter (where metric = 'REPORTING_RATE')::numeric(6, 2)         as reporting_rate,
    max(value) filter (where metric = 'REPORTING_RATE_ON_TIME')::numeric(6, 2) as on_time_rate,
    max(value) filter (where metric = 'ACTUAL_REPORTS')::integer               as actual_reports,
    max(value) filter (where metric = 'EXPECTED_REPORTS')::integer             as expected_reports
from {{ source('dhis2', 'dhis2_reporting_rates') }}
group by data_set_id, org_unit_id, period
