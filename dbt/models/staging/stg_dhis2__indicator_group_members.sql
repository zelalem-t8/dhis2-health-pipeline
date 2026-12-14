select group_id, trim(group_name) as group_name, indicator_id
from {{ source('dhis2', 'dhis2_indicator_group_members') }}
