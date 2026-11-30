select
    d.promised_on as service_date,
    d.carrier as carrier,
    count(*) as shipments,
    sum(d.freight_cents) as total_freight,
    cast(round(avg(cast(d.freight_cents as decimal(20, 2))), 0) as bigint) as mean_freight
from portal_reporting.delivery d
where d.promised_on >= :fromDate
  and d.promised_on < :untilDate
  and (:carrier = '' or d.carrier = :carrier)
  and (:depot = '' or d.depot = :depot)
group by d.promised_on, d.carrier
order by d.promised_on desc, d.carrier
limit :rowLimit
