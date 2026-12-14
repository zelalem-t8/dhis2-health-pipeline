select
    id                                   as org_unit_id,
    -- The public demo server is editable by anyone and its country-level name
    -- has been changed before; the data is Sierra Leone's, so pin that label.
    case when level = 1 then '{{ var("national_name") }}' else trim(name) end
                                         as org_unit_name,
    level,
    parent_id,
    nullif(split_part(path, '/', 2), '') as national_id,
    nullif(split_part(path, '/', 3), '') as district_id,
    nullif(split_part(path, '/', 4), '') as chiefdom_id,
    geometry,
    opening_date::date                   as opening_date,
    closed_date is null                  as is_open
from {{ source('dhis2', 'dhis2_org_units') }}
