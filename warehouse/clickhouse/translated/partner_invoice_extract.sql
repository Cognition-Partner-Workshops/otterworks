SELECT concat(
    trimBoth(h.invoice_number), ',', trimBoth(a.account_number), ',',
    h.invoice_dt, ',', toDecimalString(h.total_amount, 2), ',',
    toDecimalString(ifNull(h.tax_amount, 0), 2), ',',
    toDecimalString(h.total_amount - ifNull(p.paid, 0), 2), ',', trimBoth(h.currency_cd)
) AS report_row
FROM dw_copy.invoice_header AS h
INNER JOIN dw_copy.customer_account AS a ON a.customer_id = h.customer_id
LEFT JOIN (
    SELECT invoice_id, sumOrNull(amount) AS paid
    FROM dw_copy.payment
    GROUP BY invoice_id
) AS p ON p.invoice_id = h.invoice_id
WHERE h.bill_dt = '2027-04-19' AND h.invoice_dt >= '2020-01-01' AND h.bill_dt <= '2027-06-29'
ORDER BY h.invoice_number NULLS FIRST;
