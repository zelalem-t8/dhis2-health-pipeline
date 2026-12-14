-- National headline indicators: last 12 months vs the 12 before, with a plain-language status.
select
    i.headline_order as sort_order,
    i.headline_label as label,
    f.indicator_name,
    f.program_area,
    f.unit,
    f.current_value,
    f.previous_value,
    f.change,
    f.change_pct,
    case
        when i.higher_is_better is null or f.change is null or abs(f.change) < 0.5 then 'stable'
        when (f.change > 0) = i.higher_is_better then 'improving'
        else 'worsening'
    end as status
from {{ ref('fct_indicator_12m') }} f
join {{ ref('dim_indicator') }} i using (indicator_id)
where f.level = 1 and i.headline_order is not null
