SELECT toInt32OrNull(replaceAll(substring(posting_day, 1, 7), '-', '')) AS label,
    sum(amount) AS amount
FROM dw_copy.billing_opt_metrics
WHERE metric = 'journal'
GROUP BY label
ORDER BY label NULLS FIRST;
