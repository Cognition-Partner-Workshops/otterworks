SELECT a.account_number, h.invoice_number, h.invoice_dt AS invoice_date,
    h.currency_cd, h.total_amount, ifNull(p.paid, 0) AS paid
FROM dw_copy.invoice_header AS h
INNER JOIN dw_copy.customer_account AS a ON h.customer_id = a.customer_id
LEFT JOIN (
    SELECT invoice_id, sumOrNull(amount) AS paid
    FROM dw_copy.payment
    GROUP BY invoice_id
) AS p ON p.invoice_id = h.invoice_id
WHERE a.account_number = 'AC000042' AND h.invoice_dt BETWEEN '2027-04-01' AND '2027-04-30'
ORDER BY h.invoice_dt NULLS FIRST, h.invoice_number NULLS FIRST
LIMIT 100;
