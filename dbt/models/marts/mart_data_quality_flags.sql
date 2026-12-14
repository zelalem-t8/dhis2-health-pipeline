-- Every data-quality problem found, one row per flag. Thresholds are dbt vars.
with late_months as (
    select
        'late_reporting'::text  as check_name,
        'warning'::text         as severity,
        data_set_name,
        program_area,
        org_unit_name,
        month,
        reporting_rate          as observed,
        {{ var('late_reporting_threshold') }}::numeric as threshold,
        'National monthly reporting rate below threshold' as detail
    from {{ ref('fct_reporting_monthly') }}
    where level = 1 and is_active
      and month >= (date_trunc('month', current_date) - interval '12 months')::date
      and reporting_rate < {{ var('late_reporting_threshold') }}
),

low_completeness as (
    select
        'low_completeness', 'warning', data_set_name, program_area, org_unit_name, null::date,
        reporting_rate, {{ var('low_completeness_threshold') }}::numeric,
        'District 12-month reporting rate below threshold'
    from {{ ref('fct_reporting_12m') }}
    where level = 2 and is_active and reporting_rate < {{ var('low_completeness_threshold') }}
),

denominator as (
    select
        'coverage_over_100', 'warning', null, program_area, org_unit_name, null::date,
        current_value, {{ var('coverage_ceiling') }}::numeric,
        indicator_name || ' above 100%: population denominator likely too low'
    from {{ ref('fct_indicator_12m') }}
    where level = 2 and unit = '%' and indicator_name ilike '%coverage%'
      and current_value > {{ var('coverage_ceiling') }}
),

outliers as (
    select
        'outlier_values', 'critical', data_set_name, program_area, district_name, null::date,
        count(*)::numeric, {{ var('outlier_z_threshold') }}::numeric,
        'Facility values with modified z-score above threshold'
          || case when bool_or(result_capped) then ' (DHIS2 result limit reached; count is a minimum)' else '' end
    from {{ ref('fct_outliers') }}
    group by data_set_name, program_area, district_name
),

not_reported as (
    select
        'data_set_not_reported', 'warning', data_set_name, program_area, null, null::date,
        0::numeric, 0::numeric,
        'No reports received in the last 12 months; excluded from completeness averages'
    from {{ ref('dim_data_set') }}
    where reporting_tracked and not is_active
)

select * from late_months
union all select * from low_completeness
union all select * from denominator
union all select * from outliers
union all select * from not_reported
