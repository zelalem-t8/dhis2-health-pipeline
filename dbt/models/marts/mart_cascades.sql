-- Care cascades (ANC, immunization) for the funnel charts: each step's 12-month value and
-- how much of the first step is retained.
with steps as (
    select c.cascade, c.step_order, c.step_label, f.org_unit_name, f.level, f.current_value
    from {{ ref('cascades') }} c
    join {{ ref('fct_indicator_12m') }} f on f.indicator_id = c.indicator_id
    where f.level in (1, 2)
)

select
    cascade,
    step_order,
    step_label,
    org_unit_name,
    level,
    current_value as value,
    round(100 * current_value
          / nullif(first_value(current_value) over (
                partition by cascade, org_unit_name order by step_order), 0), 1) as pct_of_first_step
from steps
