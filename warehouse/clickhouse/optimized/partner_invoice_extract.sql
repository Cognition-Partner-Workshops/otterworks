SELECT concat(
    trimBoth(h.invoice_number), ',', trimBoth(a.account_number), ',',
    h.invoice_dt, ',', toDecimalString(h.total_amount, 2), ',',
    toDecimalString(ifNull(h.tax_amount, 0), 2), ',',
    toDecimalString(h.open_balance, 2), ',', trimBoth(h.currency_cd)
) AS report_row
FROM dw_copy.billing_opt_invoices AS h
INNER JOIN dw_copy.customer_account AS a ON a.customer_id = h.customer_id
WHERE ifNull(h.bill_dt, '') = '2027-04-19' AND h.invoice_dt >= '2020-01-01'
ORDER BY h.invoice_number NULLS FIRST;
