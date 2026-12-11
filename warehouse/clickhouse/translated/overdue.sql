WITH balances AS (
    SELECT i.customer_id, addDays(toDate(i.invoice_dt), 30) AS due_dt,
        i.total_amount - ifNull(p.paid, 0) AS open_balance
    FROM dw_copy.invoice_header AS i
    LEFT JOIN (
        SELECT invoice_id, sumOrNull(amount) AS paid
        FROM dw_copy.payment
        GROUP BY invoice_id
    ) AS p ON p.invoice_id = i.invoice_id
    WHERE i.invoice_dt >= '2020-01-01' AND i.invoice_dt < '2027-05-01'
), customer_balances AS (
    SELECT customer_id, min(due_dt) AS oldest_due_date, sum(open_balance) AS overdue_balance
    FROM balances
    WHERE open_balance > 0
    GROUP BY customer_id
)
SELECT a.account_number AS account_no, a.account_name AS customer_name,
    min(b.oldest_due_date) AS oldest_due_date, sum(b.overdue_balance) AS overdue_balance
FROM customer_balances AS b
INNER JOIN dw_copy.customer_account AS a ON a.customer_id = b.customer_id
GROUP BY a.account_number, a.account_name
ORDER BY overdue_balance DESC, a.account_number NULLS FIRST
LIMIT 10;
