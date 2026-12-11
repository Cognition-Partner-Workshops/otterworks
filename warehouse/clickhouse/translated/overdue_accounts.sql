WITH balances AS (
    SELECT i.customer_id, i.total_amount - ifNull(p.paid, 0) AS open_balance
    FROM dw_copy.invoice_header AS i
    LEFT JOIN (
        SELECT invoice_id, sumOrNull(amount) AS paid
        FROM dw_copy.payment
        GROUP BY invoice_id
    ) AS p ON p.invoice_id = i.invoice_id
    WHERE i.invoice_dt >= '2020-01-01' AND i.invoice_dt < '2027-05-01'
)
SELECT a.account_number AS account_no, sum(b.open_balance) AS overdue_balance
FROM balances AS b
INNER JOIN dw_copy.customer_account AS a ON a.customer_id = b.customer_id
WHERE b.open_balance > 0
GROUP BY a.account_number
ORDER BY overdue_balance DESC, a.account_number NULLS FIRST
LIMIT 100;
