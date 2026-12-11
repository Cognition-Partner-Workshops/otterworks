SELECT substring(h.invoice_dt, 1, 7) AS label, sum(ifNull(h.total_amount, 0)) AS amount
FROM dw_copy.invoice_header AS h
LEFT JOIN dw_copy.customer_account AS a ON h.customer_id = a.customer_id
LEFT JOIN dw_copy.customer_account AS c ON a.customer_id = c.customer_id
GROUP BY label
ORDER BY label NULLS FIRST;
