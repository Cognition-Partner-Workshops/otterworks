WITH customer_balances AS (
    SELECT customer_id, sum(open_balance) AS overdue_balance
    FROM dw_copy.billing_opt_invoices
    WHERE invoice_dt >= '2020-01-01' AND invoice_dt < '2027-05-01' AND open_balance > 0
    GROUP BY customer_id
)
SELECT a.account_number AS account_no, sum(b.overdue_balance) AS overdue_balance
FROM customer_balances AS b
INNER JOIN dw_copy.customer_account AS a ON a.customer_id = b.customer_id
GROUP BY a.account_number
ORDER BY overdue_balance DESC, a.account_number NULLS FIRST
LIMIT 100;
