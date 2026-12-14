-- Every district in the hierarchy must appear in the district profile.
select o.org_unit_id
from {{ ref('dim_org_unit') }} o
left join {{ ref('mart_district_profile') }} p using (org_unit_id)
where o.level = 2 and p.org_unit_id is null
