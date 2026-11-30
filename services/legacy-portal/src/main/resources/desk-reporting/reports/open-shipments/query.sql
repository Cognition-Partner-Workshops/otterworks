select
    d.id as shipment_id,
    d.account_id as account,
    d.depot as depot,
    d.carrier as carrier,
    d.promised_on as promise_date,
    d.shipped_units as units,
    d.freight_cents as freight
from portal_reporting.delivery d
where d.promised_on >= :fromDate
  and d.promised_on < :untilDate
  and d.delivered_on is null
  and (:account = '' or d.account_id = :account)
  and (:depot = '' or d.depot = :depot)
order by d.promised_on, d.id
limit :rowLimit
