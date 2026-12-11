WITH selected_invoices AS (
    SELECT invoice_id, customer_id, invoice_number, total_amount
    FROM dw_copy.invoice_header
    WHERE invoice_dt BETWEEN '2027-01-01' AND '2027-06-30'
), line_totals AS (
    SELECT invoice_id, sumOrNull(amount) AS invoice_line_total
    FROM dw_copy.invoice_line
    PREWHERE invoice_id IN (SELECT invoice_id FROM selected_invoices)
    GROUP BY invoice_id
)
SELECT h.invoice_number, a.account_number, h.total_amount,
    sumOrNull(l.invoice_line_total) AS line_total, h.total_amount - line_total AS difference
FROM selected_invoices AS h
INNER JOIN line_totals AS l ON l.invoice_id = h.invoice_id
INNER JOIN dw_copy.customer_account AS a ON a.customer_id = h.customer_id
GROUP BY h.invoice_number, a.account_number, h.total_amount
HAVING h.total_amount <> line_total
ORDER BY h.invoice_number NULLS FIRST
LIMIT 100;
