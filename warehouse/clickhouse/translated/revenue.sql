SELECT substring(invoice_dt, 1, 7) AS month_label,
    sumOrNull(total_amount - ifNull(tax_amount, 0)) AS revenue
FROM dw_copy.invoice_header
WHERE invoice_dt >= '2026-06-30' AND invoice_dt >= '2020-01-01'
GROUP BY month_label
ORDER BY month_label;
