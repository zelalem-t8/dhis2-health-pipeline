select
    de.data_element_id,
    de.data_element_name,
    de.data_element_label,
    de.value_type,
    de.aggregation_type,
    x.data_set_id,
    x.data_set_name,
    coalesce(ds.program_area, 'Other') as program_area,
    array_to_string(de.group_names, ', ') as dhis2_groups
from {{ ref('stg_dhis2__data_elements') }} de
left join {{ ref('int_data_element_data_set') }} x using (data_element_id)
left join {{ ref('dim_data_set') }} ds using (data_set_id)
