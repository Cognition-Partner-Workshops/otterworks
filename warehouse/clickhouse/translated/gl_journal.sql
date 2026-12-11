WITH monthly_accounts AS (
    SELECT substring(posting_dt, 1, 7) AS month_label, gl_account_id,
        ifNull(sum(debit_amount), 0) - ifNull(sum(credit_amount), 0) AS net_amount
    FROM dw_copy.gl_journal_line
    GROUP BY month_label, gl_account_id
)
SELECT toInt32OrNull(replaceAll(j.month_label, '-', '')) AS label,
    sum(j.net_amount) AS amount
FROM monthly_accounts AS j
LEFT JOIN dw_copy.gl_account AS a ON j.gl_account_id = a.gl_account_id
GROUP BY j.month_label
ORDER BY label NULLS FIRST;
