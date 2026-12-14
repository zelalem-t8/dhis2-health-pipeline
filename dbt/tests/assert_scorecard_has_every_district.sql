-- Every district in the hierarchy must appear in the scorecard.
select o.org_unit_id
from {{ ref('dim_org_unit') }} o
left join {{ ref('mart_district_scorecard') }} s using (org_unit_id)
where o.level = 2 and s.org_unit_id is null
