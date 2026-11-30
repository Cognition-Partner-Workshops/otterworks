select
    d.account_id as account,
    count(*) as shipments,
    sum(d.shipped_units) as units,
    sum(d.freight_cents) as freight,
    min(d.promised_on) as first_promise,
    max(d.promised_on) as last_promise
from portal_reporting.delivery d
where d.promised_on >= :fromDate
  and d.promised_on < :untilDate
  and (:account = '' or d.account_id = :account)
  and (:depot = '' or d.depot = :depot)
group by d.account_id
order by shipments desc, d.account_id
limit :rowLimit
