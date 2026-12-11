CREATE TABLE dw_copy.billing_opt_metrics
ENGINE = MergeTree
ORDER BY (metric, ifNull(posting_day, ''))
AS
SELECT 'billed' AS metric, invoice_dt AS posting_day,
    sum(ifNull(total_amount, 0)) AS amount
FROM dw_copy.invoice_header
GROUP BY posting_day
UNION ALL
SELECT 'collected' AS metric, payment_dt AS posting_day,
    sum(ifNull(amount, 0)) AS amount
FROM dw_copy.payment
GROUP BY posting_day
UNION ALL
SELECT 'journal' AS metric, j.posting_day AS posting_day, sum(j.net_amount) AS amount
FROM (
    SELECT posting_dt AS posting_day, gl_account_id,
        ifNull(sum(debit_amount), 0) - ifNull(sum(credit_amount), 0) AS net_amount
    FROM dw_copy.gl_journal_line
    GROUP BY posting_day, gl_account_id
) AS j
LEFT JOIN dw_copy.gl_account AS a ON j.gl_account_id = a.gl_account_id
GROUP BY j.posting_day;
