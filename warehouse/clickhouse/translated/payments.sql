SELECT substring(payment_dt, 1, 7) AS label, sum(ifNull(amount, 0)) AS amount
FROM dw_copy.payment
GROUP BY label
ORDER BY label NULLS FIRST;
