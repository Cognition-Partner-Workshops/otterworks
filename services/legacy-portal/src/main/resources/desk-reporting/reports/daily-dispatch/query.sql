select
    d.promised_on as promise_date,
    d.depot as depot,
    count(*) as shipments,
    sum(d.shipped_units) as units,
    count(distinct d.carrier) as carriers,
    sum(d.freight_cents) as freight
from portal_reporting.delivery d
where d.promised_on >= :fromDate
  and d.promised_on < :untilDate
  and (:depot = '' or d.depot = :depot)
group by d.promised_on, d.depot
order by d.promised_on desc, d.depot
limit :rowLimit
