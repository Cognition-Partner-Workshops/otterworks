WITH monthly_events AS (
    SELECT substring(invoice_dt, 1, 7) AS month_label,
        countIf(invoice_dt >= '2026-06-30') AS billed_count,
        sumIf(total_amount, invoice_dt >= '2026-06-30') AS billed,
        sum(ifNull(total_amount, 0)) AS ar_delta
    FROM dw_copy.invoice_header
    WHERE invoice_dt >= '2020-01-01'
    GROUP BY month_label
    UNION ALL
    SELECT substring(greatest(h.invoice_dt, p.payment_dt), 1, 7) AS month_label,
        toUInt64(0) AS billed_count, toDecimal128(0, 2) AS billed,
        -sum(ifNull(p.amount, 0)) AS ar_delta
    FROM dw_copy.invoice_header AS h
    INNER JOIN dw_copy.payment AS p ON p.invoice_id = h.invoice_id
    WHERE h.invoice_dt >= '2020-01-01' AND h.total_amount IS NOT NULL AND p.payment_dt IS NOT NULL
    GROUP BY month_label
), monthly_totals AS (
    SELECT month_label, sum(billed_count) AS billed_count, sum(billed) AS billed,
        sum(sum(ar_delta)) OVER (ORDER BY month_label ROWS UNBOUNDED PRECEDING) AS open_ar
    FROM monthly_events
    GROUP BY month_label
)
SELECT month_label, ifNull(toFloat64(open_ar) / nullIf(toFloat64(billed), 0) * 30, 0) AS dso
FROM monthly_totals
WHERE billed_count > 0
ORDER BY month_label;
