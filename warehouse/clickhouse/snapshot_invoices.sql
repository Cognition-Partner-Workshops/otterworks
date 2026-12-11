CREATE TABLE dw_copy.billing_opt_invoices
ENGINE = MergeTree
ORDER BY ifNull(bill_dt, '')
AS
SELECT h.invoice_id AS invoice_id, h.customer_id AS customer_id,
    h.invoice_dt AS invoice_dt, h.bill_dt AS bill_dt, h.invoice_number AS invoice_number,
    h.currency_cd AS currency_cd, h.total_amount AS total_amount, h.tax_amount AS tax_amount,
    h.total_amount - ifNull(p.paid, 0) AS open_balance,
    l.line_total AS line_total, l.line_count AS line_count
FROM dw_copy.invoice_header AS h
LEFT JOIN (
    SELECT invoice_id, sumOrNull(amount) AS paid
    FROM dw_copy.payment
    GROUP BY invoice_id
) AS p ON p.invoice_id = h.invoice_id
LEFT JOIN (
    SELECT invoice_id, sumOrNull(amount) AS line_total, count() AS line_count
    FROM dw_copy.invoice_line
    GROUP BY invoice_id
) AS l ON l.invoice_id = h.invoice_id;
