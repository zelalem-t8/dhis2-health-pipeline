-- One row per organisation unit, with its ancestors split out of the DHIS2 path
-- (path looks like /national/district/chiefdom/facility).
with src as (
    select * from {{ source('dhis2', 'dhis2_org_units') }}
)

select
    id                                as org_unit_id,
    name                              as org_unit_name,
    level,
    parent_id,
    nullif(split_part(path, '/', 2), '') as national_id,
    nullif(split_part(path, '/', 3), '') as district_id,
    nullif(split_part(path, '/', 4), '') as chiefdom_id,
    opening_date::date                as opening_date,
    closed_date::date                 as closed_date,
    closed_date is null               as is_open
from src
