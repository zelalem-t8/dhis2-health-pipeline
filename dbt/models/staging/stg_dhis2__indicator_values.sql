select
    indicator_id,
    org_unit_id,
    period,
    {{ dhis2_period_to_month('period') }} as month,
    value::numeric(12, 2)                as value,
    _loaded_at                           as loaded_at
from {{ source('dhis2', 'dhis2_indicator_values') }}
