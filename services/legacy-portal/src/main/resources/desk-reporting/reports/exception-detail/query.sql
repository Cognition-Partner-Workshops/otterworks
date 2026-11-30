select
    d.id as shipment_id,
    d.account_id as account,
    d.depot as depot,
    d.carrier as carrier,
    d.promised_on as promise_date,
    d.delivered_on as delivery_date,
    d.exception_code as exception_code,
    d.shipped_units as units
from portal_reporting.delivery d
where d.promised_on >= :fromDate
  and d.promised_on < :untilDate
  and d.exception_code is not null
  and (:depot = '' or d.depot = :depot)
  and (:exception = '' or d.exception_code = :exception)
order by d.promised_on desc, d.id desc
limit :rowLimit
