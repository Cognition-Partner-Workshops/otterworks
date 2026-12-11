SELECT month_label, sum(billed) AS billed, sum(collected) AS collected
FROM (
    SELECT substring(invoice_dt, 1, 7) AS month_label,
        sum(ifNull(total_amount, 0)) AS billed, toDecimal128(0, 2) AS collected
    FROM dw_copy.invoice_header
    WHERE invoice_dt >= '2027-04-01' AND invoice_dt >= '2020-01-01'
    GROUP BY month_label
    UNION ALL
    SELECT substring(payment_dt, 1, 7) AS month_label,
        toDecimal128(0, 2) AS billed, sum(ifNull(amount, 0)) AS collected
    FROM dw_copy.payment
    WHERE payment_dt >= '2027-04-01'
    GROUP BY month_label
)
GROUP BY month_label
ORDER BY month_label;
