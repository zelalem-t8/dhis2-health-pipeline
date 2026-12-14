-- Every cascade step in seeds/cascades.csv must have a national value.
select c.cascade, c.step_order
from {{ ref('cascades') }} c
left join {{ ref('mart_cascades') }} m
  on m.cascade = c.cascade and m.step_order = c.step_order and m.level = 1
where m.value is null
