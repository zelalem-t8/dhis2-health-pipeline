select
    o.org_unit_id,
    o.org_unit_name,
    o.level,
    l.level_name,
    o.parent_id,
    o.district_id,
    d.org_unit_name  as district_name,
    o.chiefdom_id,
    c.org_unit_name  as chiefdom_name,
    o.is_open
from {{ ref('stg_dhis2__org_units') }} o
join {{ ref('org_unit_levels') }} l on l.level = o.level
left join {{ ref('stg_dhis2__org_units') }} d on d.org_unit_id = o.district_id
left join {{ ref('stg_dhis2__org_units') }} c on c.org_unit_id = o.chiefdom_id
