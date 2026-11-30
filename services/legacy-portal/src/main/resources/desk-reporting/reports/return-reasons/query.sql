select
    r.reason_code as reason,
    count(*) as cases,
    sum(r.units) as units,
    sum(r.credit_cents) as issued_credit,
    sum(case when r.closed_on is null then 1 else 0 end) as open_cases
from portal_reporting.return_case r
join portal_reporting.delivery d on d.id = r.delivery_id
where r.opened_on >= :fromDate
  and r.opened_on < :untilDate
  and (:reason = '' or r.reason_code = :reason)
  and (:depot = '' or d.depot = :depot)
group by r.reason_code
order by cases desc, r.reason_code
limit :rowLimit
