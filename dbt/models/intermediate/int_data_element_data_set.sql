-- One data set per data element (an element can sit in several): the first by name.
select distinct on (de.data_element_id)
    de.data_element_id,
    ds.data_set_id,
    ds.data_set_name,
    ds.period_type
from {{ ref('stg_dhis2__data_elements') }} de
cross join lateral unnest(de.data_set_ids) as x(data_set_id)
join {{ ref('stg_dhis2__data_sets') }} ds on ds.data_set_id = x.data_set_id
order by de.data_element_id, ds.data_set_name
