select
    d.depot as depot,
    r.disposition as disposition,
    count(*) as cases,
    sum(r.units) as units,
    sum(r.credit_cents) as credit,
    min(r.opened_on) as oldest
from portal_reporting.return_case r
join portal_reporting.delivery d on d.id = r.delivery_id
where r.opened_on >= :fromDate
  and r.opened_on < :untilDate
  and r.closed_on is null
  and (:depot = '' or d.depot = :depot)
group by d.depot, r.disposition
order by d.depot, r.disposition
limit :rowLimit
