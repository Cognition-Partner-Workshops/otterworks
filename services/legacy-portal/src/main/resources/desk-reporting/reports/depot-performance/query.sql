select
    d.depot as depot,
    count(*) as shipments,
    sum(d.shipped_units) as units,
    sum(case when d.delivered_on is not null then 1 else 0 end) as delivered,
    sum(case when d.delivered_on <= d.promised_on then 1 else 0 end) as on_time,
    sum(case when d.delivered_on > d.promised_on then 1 else 0 end) as late,
    sum(case when d.delivered_on is null then 1 else 0 end) as open
from portal_reporting.delivery d
where d.promised_on >= :fromDate
  and d.promised_on < :untilDate
  and (:depot = '' or d.depot = :depot)
group by d.depot
order by d.depot
limit :rowLimit
