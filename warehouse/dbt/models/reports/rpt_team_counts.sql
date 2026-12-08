-- M_TEAM_COUNTS
select t.team_id, {{ td_text('t.team_name') }} as team_name, count(m.team_member_id) as member_count
from {{ ref('team') }} as t
left join {{ ref('team_member') }} as m on t.team_id = m.team_id
group by t.team_id, {{ td_text('t.team_name') }}
