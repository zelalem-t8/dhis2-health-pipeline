select
    id                 as data_element_id,
    code               as data_element_code,
    trim(name)         as data_element_name,
    coalesce(nullif(trim(form_name), ''), trim(short_name), trim(name)) as data_element_label,
    value_type,
    aggregation_type,
    data_set_ids,
    group_names
from {{ source('dhis2', 'dhis2_data_elements') }}
