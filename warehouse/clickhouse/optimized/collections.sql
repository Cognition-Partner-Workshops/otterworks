SELECT substring(posting_day, 1, 7) AS month_label,
    sumIf(amount, metric = 'billed') AS billed,
    sumIf(amount, metric = 'collected') AS collected
FROM dw_copy.billing_opt_metrics
WHERE metric IN ('billed', 'collected') AND posting_day >= '2027-04-01'
GROUP BY month_label
ORDER BY month_label;
