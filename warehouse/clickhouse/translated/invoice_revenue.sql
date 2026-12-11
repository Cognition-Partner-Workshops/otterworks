SELECT substring(h.invoice_dt, 1, 7) AS label, sum(ifNull(h.total_amount, 0)) AS amount
FROM dw_copy.invoice_header AS h
INNER JOIN dw_copy.customer_account AS a ON a.customer_id = h.customer_id
GROUP BY label
ORDER BY label NULLS FIRST;
