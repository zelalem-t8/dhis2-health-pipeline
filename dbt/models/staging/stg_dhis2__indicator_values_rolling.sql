select indicator_id, org_unit_id, window_label, value::numeric(18, 2) as value
from {{ source('dhis2', 'dhis2_indicator_values_rolling') }}
