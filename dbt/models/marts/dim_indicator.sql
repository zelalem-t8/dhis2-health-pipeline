select
    i.indicator_id,
    i.indicator_name,
    i.indicator_short_name,
    p.program_area,
    p.program_source,
    (select string_agg(g.group_name, ', ' order by g.group_name)
       from {{ ref('stg_dhis2__indicator_group_members') }} g
      where g.indicator_id = i.indicator_id) as dhis2_groups,
    i.indicator_type,
    u.unit,
    u.is_rate,
    h.label            as headline_label,
    h.sort_order       as headline_order,
    h.higher_is_better,
    i.description,
    i.numerator_description,
    i.denominator_description
from {{ ref('stg_dhis2__indicators') }} i
join {{ ref('int_indicator_program') }} p using (indicator_id)
left join {{ ref('indicator_units') }} u using (indicator_type)
left join {{ ref('headline_indicators') }} h using (indicator_id)
