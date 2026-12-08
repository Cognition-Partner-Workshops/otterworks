# Model review: map-draft-2

## Your data in MongoDB

19 source tables become 16 collections: 14 hold one table each, and 2 also carry 3 smaller tables embedded inside their documents (3 as arrays, 0 as one subdocument). The most common reason a table keeps its own collection: other tables also point at it, so it keeps its own collection (13 of 20 references). The most common reason a table is embedded: written together with its parent (2 of 3 embeds).

### Examples

_No rehearsal sample for Root document: re-render with --samples (schema-modeling step 7)._

_No rehearsal sample for Embedded child array: re-render with --samples (schema-modeling step 7)._

_No rehearsal sample for Reference: re-render with --samples (schema-modeling step 7)._

### Known limits

- 13 of 27 relationship choices follow the schema alone (assumed), not measured data or app code.
- 0 questions are still open; they are listed below.
- No rehearsal sample yet: examples appear once the page is re-rendered with --samples.

## Review

- **Draft:** 16 collections, 3 embedded tables, 0 tables excluded.
- **Evidence:** of 27 relationship choices, 14 rest on measured data or app code and 0 on a recorded decision (`derived`); the rest follow the schema alone (`assumed`).
- **Decisions:** 0 kinds of question, 0 items. The draft already applies each proposal; answer each group with one line in `.migration/answers.txt` (template below).


**Answers template.** Copy it to `.migration/answers.txt` and replace each `<...>` with who decided and why. `accept` keeps the embeds and copied fields a rule proposed (from the schema alone), `reject` makes its embeds references, `except` exempts tables, `close` settles every question of a kind. Delete lines you are not ready to answer.

```
accept query_extended_reference: <who said so, and why>  # 3 tables: SUBSCRIPTIONS, RATING_RESULTS, INVOICES; copies only: to drop them, unconfirm the access pattern and re-propose
```

## tenants

From `TENANTS` with `NOTIFICATIONS` embedded.

```js
{
  _id: string,  // ID
  name: string,  // NAME
  taxExempt: bool,  // TAX_EXEMPT_YN
  statusCd: long,  // STATUS_CD
  notifications: [{  // NOTIFICATIONS, 1:N derived
    id: string,  // ID
    kindCd: long,  // KIND_CD
    sentAt: date,  // SENT_AT
  }],
}
```

Why:
- TENANTS → SUBSCRIPTIONS, INVOICES: **reference**, other tables also point at it, so it keeps its own collection (derived)
- TENANTS → USAGE_EVENTS, CREDIT_NOTES: **reference**, the app reads it on its own (derived)
- TENANTS → RATING_PERIODS, CUSTOMER_MASTER, INVOICE_LINE, INVOICE_HEADER: **reference**, other tables also point at it, so it keeps its own collection (assumed)
- TENANTS → DUNNING_ATTEMPTS: **reference**, it is embedded under another parent; this one is referenced (derived)
- TENANTS → NOTIFICATIONS: **embed**, written together with its parent (derived)
- TENANTS → SUBSCRIPTIONS_HIST, CUSTOMER_MASTER_HIST: **reference**, another parent owns it; this one is referenced (derived)

## invoices

From `INVOICES` with `INVOICE_LINES`, `DUNNING_ATTEMPTS` embedded.

```js
{
  _id: string,  // ID
  tenantId: string,  // TENANT_ID
  periodId: string,  // PERIOD_ID
  issuedAt: date,  // ISSUED_AT
  subtotal: decimal,  // SUBTOTAL
  tax: decimal,  // TAX
  total: decimal,  // TOTAL
  statusCd: long,  // STATUS_CD
  ratingPeriods.periodEnd: date,  // copied from RATING_PERIODS.PERIOD_END
  ratingPeriods.periodStart: date,  // copied from RATING_PERIODS.PERIOD_START
  lines: [{  // INVOICE_LINES, 1:N derived
    lineNo: long,  // LINE_NO
    id: string,  // ID
    lineType: string,  // LINE_TYPE
    description: string,  // DESCRIPTION
    amount: decimal,  // AMOUNT
  }],
  dunningAttempts: [{  // DUNNING_ATTEMPTS, 1:N derived
    attemptNo: long,  // ATTEMPT_NO
    id: string,  // ID
    tenantId: string,  // TENANT_ID
    scheduledFor: date,  // SCHEDULED_FOR
    statusCd: long,  // STATUS_CD
  }],
}
```

Why:
- TENANTS, RATING_PERIODS → INVOICES: **reference**, other tables also point at it, so it keeps its own collection (derived)
- RATING_PERIODS → INVOICES: **copy**, the app reads these parent fields with it (assumed)
- INVOICES → INVOICE_LINES: **embed**, written together with its parent (derived)
- TENANTS → DUNNING_ATTEMPTS: **reference**, it is embedded under another parent; this one is referenced (derived)
- INVOICES → DUNNING_ATTEMPTS: **embed**, the app reads it by parent id (derived)

## codes

From `CODES`.

## plans

From `PLANS`.

Why:
- PLANS → SUBSCRIPTIONS: **reference**, other tables also point at it, so it keeps its own collection (derived)
- PLANS → SUBSCRIPTIONS: **copy**, the app reads these parent fields with it (assumed)
- PLANS → SUBSCRIPTIONS_HIST: **reference**, another parent owns it; this one is referenced (derived)

## subscriptions

From `SUBSCRIPTIONS`.

Why:
- TENANTS, PLANS → SUBSCRIPTIONS: **reference**, other tables also point at it, so it keeps its own collection (derived)
- PLANS → SUBSCRIPTIONS: **copy**, the app reads these parent fields with it (assumed)
- SUBSCRIPTIONS → RATING_RESULTS: **reference**, other tables also point at it, so it keeps its own collection (assumed)
- SUBSCRIPTIONS → SUBSCRIPTIONS_HIST: **reference**, it grows without limit (derived)

## usageEvents

From `USAGE_EVENTS`.

Why:
- TENANTS → USAGE_EVENTS: **reference**, the app reads it on its own (derived)

## ratingPeriods

From `RATING_PERIODS`.

Why:
- TENANTS → RATING_PERIODS: **reference**, other tables also point at it, so it keeps its own collection (assumed)
- RATING_PERIODS → RATING_RESULTS: **reference**, other tables also point at it, so it keeps its own collection (assumed)
- RATING_PERIODS → RATING_RESULTS, INVOICES: **copy**, the app reads these parent fields with it (assumed)
- RATING_PERIODS → INVOICES: **reference**, other tables also point at it, so it keeps its own collection (derived)

## ratingResults

From `RATING_RESULTS`.

Why:
- RATING_PERIODS, SUBSCRIPTIONS → RATING_RESULTS: **reference**, other tables also point at it, so it keeps its own collection (assumed)
- RATING_PERIODS → RATING_RESULTS: **copy**, the app reads these parent fields with it (assumed)

## creditNotes

From `CREDIT_NOTES`.

Why:
- TENANTS → CREDIT_NOTES: **reference**, the app reads it on its own (derived)

## billingAuditLog

From `BILLING_AUDIT_LOG`.

## subscriptionsHist

From `SUBSCRIPTIONS_HIST`.

Why:
- TENANTS, PLANS → SUBSCRIPTIONS_HIST: **reference**, another parent owns it; this one is referenced (derived)
- SUBSCRIPTIONS → SUBSCRIPTIONS_HIST: **reference**, it grows without limit (derived)

## customerMaster

From `CUSTOMER_MASTER`.

Why:
- TENANTS → CUSTOMER_MASTER: **reference**, other tables also point at it, so it keeps its own collection (assumed)
- CUSTOMER_MASTER → CUSTOMER_MASTER_HIST: **reference**, a pointer column without a foreign key (assumed)
- CUSTOMER_MASTER → INVOICE_LINE, INVOICE_HEADER: **reference**, other tables also point at it, so it keeps its own collection (assumed)

## customerMasterHist

From `CUSTOMER_MASTER_HIST`.

Why:
- CUSTOMER_MASTER → CUSTOMER_MASTER_HIST: **reference**, a pointer column without a foreign key (assumed)
- TENANTS → CUSTOMER_MASTER_HIST: **reference**, another parent owns it; this one is referenced (derived)

## entityAttrValue

From `ENTITY_ATTR_VALUE`.

## invoiceLine

From `INVOICE_LINE`.

Why:
- INVOICE_HEADER, CUSTOMER_MASTER, TENANTS → INVOICE_LINE: **reference**, other tables also point at it, so it keeps its own collection (assumed)

## invoiceHeader

From `INVOICE_HEADER`.

Why:
- INVOICE_HEADER → INVOICE_LINE: **reference**, other tables also point at it, so it keeps its own collection (assumed)
- CUSTOMER_MASTER, TENANTS → INVOICE_HEADER: **reference**, other tables also point at it, so it keeps its own collection (assumed)
