select
    x.data_element_id,
    x.data_element_name,
    x.org_unit_id,
    o.org_unit_name   as facility_name,
    o.chiefdom_name,
    o.district_name,
    x.month,
    x.value,
    x.median,
    x.times_median,
    x.z_score,
    x.algorithm,
    x.result_capped
from {{ ref('stg_dhis2__outliers') }} x
join {{ ref('dim_org_unit') }} o using (org_unit_id)
where x.z_score > {{ var('outlier_z_threshold') }}
