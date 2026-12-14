-- One program area per indicator. An explicit override wins; otherwise the most specific
-- DHIS2 indicator group (lowest priority number in the seed); otherwise 'Other'.
with by_group as (
    select
        m.indicator_id,
        p.program_area,
        row_number() over (partition by m.indicator_id order by p.priority, m.group_name) as rn
    from {{ ref('stg_dhis2__indicator_group_members') }} m
    join {{ ref('indicator_group_programs') }} p using (group_name)
)

select
    i.indicator_id,
    coalesce(o.program_area, g.program_area, 'Other') as program_area,
    case when o.indicator_id is not null then 'override'
         when g.indicator_id is not null then 'indicator group'
         else 'default' end                            as program_source
from {{ ref('stg_dhis2__indicators') }} i
left join {{ ref('indicator_program_overrides') }} o using (indicator_id)
left join by_group g on g.indicator_id = i.indicator_id and g.rn = 1
