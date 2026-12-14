-- One row per district: 12-month values of each indicator plus reporting completeness.
with ind as (
    select r.org_unit_id, i.indicator_code, r.value
    from {{ ref('stg_dhis2__indicator_values_rolling') }} r
    join {{ ref('dim_indicator') }} i using (indicator_id)
),

rr as (
    select r.org_unit_id, r.reporting_rate, r.on_time_rate
    from {{ ref('stg_dhis2__reporting_rates_rolling') }} r
    join {{ ref('stg_dhis2__data_sets') }} ds using (data_set_id)
    where ds.data_set_code = '{{ var("quality_data_set") }}'
),

outliers as (
    select district_name, count(*) as outlier_values
    from {{ ref('fct_outliers') }}
    group by district_name
)

select
    o.org_unit_id,
    o.org_unit_name as district_name,
    {%- for code in ['anc1_coverage', 'anc2_coverage', 'anc3_coverage', 'anc1_3_dropout',
                     'skilled_birth_att', 'phu_delivery_rate', 'penta3_coverage',
                     'penta1_3_dropout', 'measles_coverage'] %}
    max(ind.value) filter (where ind.indicator_code = '{{ code }}') as {{ code }},
    {%- endfor %}
    max(rr.reporting_rate)               as reporting_rate,
    max(rr.on_time_rate)                 as on_time_rate,
    coalesce(max(ol.outlier_values), 0)  as outlier_values,
    max(rr.reporting_rate) < {{ var('low_completeness_threshold') }} as low_completeness
from {{ ref('dim_org_unit') }} o
left join ind on ind.org_unit_id = o.org_unit_id
left join rr on rr.org_unit_id = o.org_unit_id
left join outliers ol on ol.district_name = o.org_unit_name
where o.level = 2
group by o.org_unit_id, o.org_unit_name
