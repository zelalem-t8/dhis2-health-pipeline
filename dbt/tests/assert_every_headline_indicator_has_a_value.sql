-- Each indicator listed in seeds/headline_indicators.csv must produce a national value.
select h.indicator_id
from {{ ref('headline_indicators') }} h
left join {{ ref('mart_headline_kpis') }} k on k.sort_order = h.sort_order
where k.current_value is null
