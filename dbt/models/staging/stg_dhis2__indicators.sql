select
    id                       as indicator_id,
    code                     as indicator_code,
    indicator_group,
    name                     as indicator_name,
    short_name               as indicator_short_name,
    description,
    numerator_description,
    denominator_description,
    indicator_type,
    factor
from {{ source('dhis2', 'dhis2_indicators') }}
