select
    r.id as case_id,
    d.id as shipment_id,
    d.account_id as account,
    r.opened_on as opened,
    r.closed_on as closed,
    r.reason_code as reason,
    r.disposition as disposition,
    r.units as units,
    r.credit_cents as credit
from portal_reporting.return_case r
join portal_reporting.delivery d on d.id = r.delivery_id
where r.opened_on >= :fromDate
  and r.opened_on < :untilDate
  and (:account = '' or d.account_id = :account)
  and (:reason = '' or r.reason_code = :reason)
order by r.opened_on desc, r.id desc
limit :rowLimit
