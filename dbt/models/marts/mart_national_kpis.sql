-- Headline figures for the dashboard: national values over the rolling 12 months.
select
    i.indicator_code,
    i.indicator_name,
    r.value
from {{ ref('stg_dhis2__indicator_values_rolling') }} r
join {{ ref('dim_indicator') }} i using (indicator_id)
join {{ ref('dim_org_unit') }} o using (org_unit_id)
where o.level = 1

union all

select
    'reporting_rate',
    ds.data_set_name || ' reporting rate',
    r.reporting_rate
from {{ ref('stg_dhis2__reporting_rates_rolling') }} r
join {{ ref('stg_dhis2__data_sets') }} ds using (data_set_id)
join {{ ref('dim_org_unit') }} o using (org_unit_id)
where o.level = 1 and ds.data_set_code = '{{ var("quality_data_set") }}'
