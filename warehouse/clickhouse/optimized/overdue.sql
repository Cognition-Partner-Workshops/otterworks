WITH customer_balances AS (
    SELECT customer_id, min(invoice_dt) AS oldest_invoice_date, sum(open_balance) AS overdue_balance
    FROM dw_copy.billing_opt_invoices
    WHERE invoice_dt >= '2020-01-01' AND invoice_dt < '2027-05-01' AND open_balance > 0
    GROUP BY customer_id
)
SELECT a.account_number AS account_no, a.account_name AS customer_name,
    addDays(toDate(min(b.oldest_invoice_date)), 30) AS oldest_due_date,
    sum(b.overdue_balance) AS overdue_balance
FROM customer_balances AS b
INNER JOIN dw_copy.customer_account AS a ON a.customer_id = b.customer_id
GROUP BY a.account_number, a.account_name
ORDER BY overdue_balance DESC, a.account_number NULLS FIRST
LIMIT 10;
