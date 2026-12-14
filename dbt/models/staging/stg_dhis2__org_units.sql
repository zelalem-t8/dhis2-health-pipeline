-- One row per organisation unit, with ancestors split out of the DHIS2 path
-- (/national/district/chiefdom/facility).
select
    id                                   as org_unit_id,
    trim(name)                           as org_unit_name,
    level,
    parent_id,
    nullif(split_part(path, '/', 2), '') as national_id,
    nullif(split_part(path, '/', 3), '') as district_id,
    nullif(split_part(path, '/', 4), '') as chiefdom_id,
    geometry,
    opening_date::date                   as opening_date,
    closed_date is null                  as is_open
from {{ source('dhis2', 'dhis2_org_units') }}
