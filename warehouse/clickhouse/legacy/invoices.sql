SEL CAST(CAST(invoices.INVOICE_DT AS FORMAT 'YYYY-MM') AS CHAR(7)) AS LABEL,
  SUM(ZEROIFNULL(invoices.TOTAL_AMOUNT)) AS AMOUNT
FROM dw_copy.invoice_header AS invoices
LEFT JOIN dw_copy.customer_account AS accounts ON invoices.CUSTOMER_ID = accounts.CUSTOMER_ID
LEFT JOIN dw_copy.customer_account AS customers ON accounts.CUSTOMER_ID = customers.CUSTOMER_ID
GROUP BY 1
ORDER BY 1
