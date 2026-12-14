select
    o.org_unit_id,
    o.org_unit_name,
    o.level,
    l.level_name,
    o.parent_id,
    o.district_id,
    d.org_unit_name as district_name,
    o.chiefdom_id,
    c.org_unit_name as chiefdom_name,
    o.is_open,
    -- Outer ring of the (largest) polygon as a JSON array of [lng, lat], for map charts.
    case o.geometry ->> 'type'
        when 'Polygon' then (o.geometry -> 'coordinates' -> 0)::text
        when 'MultiPolygon' then (
            select (p -> 0)::text
            from jsonb_array_elements(o.geometry -> 'coordinates') p
            order by jsonb_array_length(p -> 0) desc
            limit 1)
    end as boundary
from {{ ref('stg_dhis2__org_units') }} o
join {{ ref('org_unit_levels') }} l on l.level = o.level
left join {{ ref('stg_dhis2__org_units') }} d on d.org_unit_id = o.district_id
left join {{ ref('stg_dhis2__org_units') }} c on c.org_unit_id = o.chiefdom_id
