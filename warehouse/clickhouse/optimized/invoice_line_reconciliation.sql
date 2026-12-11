SELECT h.invoice_number, a.account_number, h.total_amount,
    sumOrNull(h.line_total) AS line_total, h.total_amount - line_total AS difference
FROM dw_copy.billing_opt_invoices AS h
INNER JOIN dw_copy.customer_account AS a ON a.customer_id = h.customer_id
WHERE h.invoice_dt BETWEEN '2027-01-01' AND '2027-06-30' AND h.line_count > 0
GROUP BY h.invoice_number, a.account_number, h.total_amount
HAVING h.total_amount <> line_total
ORDER BY h.invoice_number NULLS FIRST
LIMIT 100;
