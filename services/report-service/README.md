# Report service

## Finance warehouse consumer

Treat this consumer as a separate repository owned by **@otterworks/finance-reporting**.
It reads the billing lakehouse on demand
(and is intended for daily 06:00 invocation by an external scheduler; none is installed here).

`GET /api/v1/reports/finance-reconciliation?period=202611` returns JSON with
`period`, `invoicedTotal`, `paidTotal`, `arGlBalance`, `variance` and
`unreconciledInvoices`. Period must be YYYYMM. Invalid input returns 400;
warehouse failures return 503. Set `finance.warehouse.enabled=false` to remove
the endpoint and warehouse bean. The flag defaults on; creating the Spring
context does not open a warehouse connection. Set `FINANCE_WAREHOUSE_URL`
to select the gateway (default `http://127.0.0.1:8765`).

### Schema and reconciliation
This is a monthly **activity** reconciliation, not a cumulative AR aging report.
All tables below are in the billing lakehouse:
- INVOICE_HDR: INVOICE_ID, CUSTOMER_ID, INVOICE_NUMBER, INVOICE_DT, TOTAL_AMOUNT
  (invoice total including tax).
- PAYMENT: INVOICE_ID, PAYMENT_DT, AMOUNT (all payments in the selected month,
  including settlement of earlier invoices).
- GL_JOURNAL_LINE: GL_ACCOUNT_ID, POSTING_DT, DEBIT_AMOUNT, CREDIT_AMOUNT.
- GL_ACCOUNT: GL_ACCOUNT_ID, ACCOUNT_NUMBER (AR account 1200).
- CUSTOMER_ACCOUNT: CUSTOMER_ID, ACCOUNT_NUMBER.

Independent invoice, payment and journal aggregates prevent join fan-out.
AR GL movement is debits minus credits posted in the selected month.
Variance = invoice total minus paid total minus AR GL movement; mismatches are
reported, not suppressed. Empty periods produce a zero-valued summary.
Amounts are exact decimals. There is no FX conversion; these totals assume one
reporting currency. The seeded estate contains multiple currencies, so its
contract aggregates are mechanical control totals, not an FX-normalized ledger.
The unrelated migration ledger in the existing `reconciliation` package is unchanged.

The second query lists up to 25 underpaid invoices from the selected invoice month,
with all-date payment totals. There is no due-date column: this report uses
a **net-30 policy**, due date = INVOICE_DT + 30 days. Invoices must be more than
30 days past that derived due date. The API retains its existing invoiceNo,
accountNo, invoiceDate, daysOverdue, amountDue and paid fields, mapped from
INVOICE_NUMBER, ACCOUNT_NUMBER, formatted INVOICE_DT, derived days overdue,
TOTAL_AMOUNT and summed AMOUNT. Ordering is days overdue descending, then INVOICE_ID.
An empty result is an empty list. No CSV endpoint is provided.

Invoice dates before 2020-01-01 are excluded.

### Checks

```sh
mvn -B test
```
