select
    id          as data_set_id,
    code        as data_set_code,
    name        as data_set_name,
    period_type,
    timely_days
from {{ source('dhis2', 'dhis2_data_sets') }}
