-- Every mapped district must appear in the district profile. Districts
-- without a boundary are skipped: the public demo server sometimes gains
-- ad-hoc test districts with no data, which the profile rightly leaves out.
select o.org_unit_id
from {{ ref('dim_org_unit') }} o
left join {{ ref('mart_district_profile') }} p using (org_unit_id)
where o.level = 2 and o.boundary is not null and p.org_unit_id is null
