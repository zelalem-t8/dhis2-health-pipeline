select
    data_element_id,
    trim(data_element_name)               as data_element_name,
    category_option_combo_name,
    org_unit_id,
    period,
    {{ dhis2_period_to_month('period') }} as month,
    category_option_combo_id,
    attribute_option_combo_id,
    value,
    median,
    z_score::numeric(12, 1)               as z_score,
    case when median > 0 then round(value / median, 1) end as times_median,
    lower_bound,
    upper_bound,
    algorithm,
    capped                                as result_capped
from {{ source('dhis2', 'dhis2_outliers') }}
