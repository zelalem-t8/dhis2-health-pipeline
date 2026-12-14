-- Every data-quality problem found, one row per flag. Thresholds are dbt vars.
with late_months as (
    select
        'late_reporting'                    as check_name,
        'warning'                           as severity,
        org_unit_name,
        month,
        reporting_rate                      as observed,
        {{ var('late_reporting_threshold') }}::numeric as threshold,
        'National reporting rate below threshold; month treated as incomplete' as detail
    from {{ ref('fct_reporting_monthly') }}
    where level = 1
      and data_set_code = '{{ var("quality_data_set") }}'
      and reporting_rate < {{ var('late_reporting_threshold') }}
),

low_completeness as (
    select
        'low_completeness',
        'warning',
        district_name,
        null::date,
        reporting_rate,
        {{ var('low_completeness_threshold') }}::numeric,
        'District 12-month reporting rate below threshold'
    from {{ ref('mart_district_scorecard') }}
    where low_completeness
),

denominator as (
    select
        'coverage_over_100',
        'warning',
        o.org_unit_name,
        null::date,
        r.value,
        {{ var('coverage_ceiling') }}::numeric,
        i.indicator_name || ' above 100%: population denominator likely too low'
    from {{ ref('stg_dhis2__indicator_values_rolling') }} r
    join {{ ref('dim_indicator') }} i using (indicator_id)
    join {{ ref('dim_org_unit') }} o using (org_unit_id)
    where o.level = 2
      and i.indicator_code like '%coverage'
      and r.value > {{ var('coverage_ceiling') }}
),

outliers as (
    select
        'outlier_values',
        'critical',
        district_name,
        null::date,
        count(*)::numeric,
        {{ var('outlier_z_threshold') }}::numeric,
        'Facility values with modified z-score above threshold'
          || case when bool_or(result_capped) then ' (DHIS2 result limit reached; count is a minimum)' else '' end
    from {{ ref('fct_outliers') }}
    group by district_name
)

select * from late_months
union all select * from low_completeness
union all select * from denominator
union all select * from outliers
