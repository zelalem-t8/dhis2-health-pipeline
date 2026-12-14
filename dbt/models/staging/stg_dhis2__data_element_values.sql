select
    data_element_id,
    org_unit_id,
    period,
    {{ dhis2_period_to_month('period') }} as month,
    value
from {{ source('dhis2', 'dhis2_data_element_values') }}
