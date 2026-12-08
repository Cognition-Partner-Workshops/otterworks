# Model review: map-draft-1

## Your data in MongoDB

19 source tables become 16 collections: 14 hold one table each, and 2 also carry 3 smaller tables embedded inside their documents (3 as arrays, 0 as one subdocument). The most common reason a table keeps its own collection: other tables also point at it, so it keeps its own collection (13 of 20 references). The most common reason a table is embedded: written together with its parent (2 of 3 embeds).

### Examples

_No rehearsal sample for Root document: re-render with --samples (schema-modeling step 7)._

_No rehearsal sample for Embedded child array: re-render with --samples (schema-modeling step 7)._

_No rehearsal sample for Reference: re-render with --samples (schema-modeling step 7)._

### Known limits

- 13 of 27 relationship choices follow the schema alone (assumed), not measured data or app code.
- 69 questions are still open; they are listed below.
- No rehearsal sample yet: examples appear once the page is re-rendered with --samples.

## Review

- **Draft:** 16 collections, 3 embedded tables, 0 tables excluded.
- **Evidence:** of 27 relationship choices, 14 rest on measured data or app code and 0 on a recorded decision (`derived`); the rest follow the schema alone (`assumed`).
- **Decisions:** 15 kinds of question, 69 items. The draft already applies each proposal; answer each group with one line in `.migration/answers.txt` (template below).

1. **date_format_assumed** (16): text date column: the format is the family default, not read from data; confirm or the harness fails the field as unconverted  
   Applies to: SUBSCRIPTIONS_HIST, CUSTOMER_MASTER, CUSTOMER_MASTER_HIST, ENTITY_ATTR_VALUE, INVOICE_LINE, INVOICE_HEADER
2. **plsql_unit_needs_manual_review** (10)
3. **trigger_business_logic** (4)  
   Applies to: SUBSCRIPTIONS, USAGE_EVENTS, CUSTOMER_MASTER
4. **unparsed_statement** (4)
5. **scheduler_job** (2): batch logic lives in the database; needs an owner after migration
6. **code_lookup** (10): keep the numeric code; resolve to a label in the app or a codes collection  
   Applies to: TENANTS, PLANS, SUBSCRIPTIONS, USAGE_EVENTS, INVOICES, SUBSCRIPTIONS_HIST, CUSTOMER_MASTER, CUSTOMER_MASTER_HIST and 2 more
7. **date_as_string** (6)  
   Applies to: SUBSCRIPTIONS_HIST, CUSTOMER_MASTER, CUSTOMER_MASTER_HIST, ENTITY_ATTR_VALUE, INVOICE_LINE, INVOICE_HEADER
8. **unenforced_pointer** (5): treat as reference; verify pointer resolves before embedding anything  
   Applies to: SUBSCRIPTIONS_HIST, CUSTOMER_MASTER, CUSTOMER_MASTER_HIST, INVOICE_LINE, INVOICE_HEADER
9. **copy_maintenance** (3): fields copied from PLANS into SUBSCRIPTIONS: freeze or follow the source on read? Confirm there are no writers outside the scanned code, else the copy goes stale  
   Applies to: SUBSCRIPTIONS, RATING_RESULTS, INVOICES
10. **csv_list** (3)  
   Applies to: CUSTOMER_MASTER, CUSTOMER_MASTER_HIST, INVOICE_LINE
11. **repeating_group** (2): collapse each numbered series into one array field; needs app evidence, mapped 1:1 until then  
   Applies to: CUSTOMER_MASTER, CUSTOMER_MASTER_HIST
12. **polymorphic_pointer** (1): polymorphic reference (ENTITY_TYPE, ENTITY_ID): store as {coll: <type>, id: <id>} or one optional ref field per type; it cannot be embedded or FK-joined; confirm the type domain  
   Applies to: ENTITY_ATTR_VALUE
13. **reference_data_candidate** (1): confirm with the application whether this is a lookup table before treating it as reference_data  
   Applies to: ENTITY_ATTR_VALUE
14. **unbounded_append** (1): SUBSCRIPTIONS_HIST rows are appended by the routine or trigger that updates SUBSCRIPTIONS; confirm per-parent counts are bounded (data profile) before embedding, otherwise keep a reference and consider a bucket or computed summary on SUBSCRIPTIONS  
   Applies to: SUBSCRIPTIONS_HIST
15. **unrated_access_basis** (1): decision rests on cold/unrated reads: confirm call rate before load  
   Applies to: DUNNING_ATTEMPTS

**Answers template.** Copy it to `.migration/answers.txt` and replace each `<...>` with who decided and why. `accept` keeps the embeds and copied fields a rule proposed (from the schema alone), `reject` makes its embeds references, `except` exempts tables, `close` settles every question of a kind. Delete lines you are not ready to answer.

```
accept query_extended_reference: <who said so, and why>  # 3 tables: SUBSCRIPTIONS, RATING_RESULTS, INVOICES; copies only: to drop them, unconfirm the access pattern and re-propose
close date_format_assumed: <who said so, and why>  # 16 questions
close plsql_unit_needs_manual_review: <who said so, and why>  # 10 questions
close trigger_business_logic: <who said so, and why>  # 4 questions
close unparsed_statement: <who said so, and why>  # 4 questions
close scheduler_job: <who said so, and why>  # 2 questions
close code_lookup: <who said so, and why>  # 10 questions
close date_as_string: <who said so, and why>  # 6 questions
close unenforced_pointer: <who said so, and why>  # 5 questions
close copy_maintenance: <who said so, and why>  # 3 questions
close csv_list: <who said so, and why>  # 3 questions
close repeating_group: <who said so, and why>  # 2 questions
close polymorphic_pointer: <who said so, and why>  # 1 questions
close reference_data_candidate: <who said so, and why>  # 1 questions
close unbounded_append: <who said so, and why>  # 1 questions
close unrated_access_basis: <who said so, and why>  # 1 questions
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

Open questions (1):
- **code_lookup** (TENANTS): keep the numeric code; resolve to a label in the app or a codes collection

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

Open questions (3):
- **copy_maintenance** (INVOICES): fields copied from RATING_PERIODS into INVOICES: freeze or follow the source on read? Confirm there are no writers outside the scanned code, else the copy goes stale
- **unrated_access_basis** (DUNNING_ATTEMPTS): decision rests on cold/unrated reads: confirm call rate before load
- **code_lookup** (INVOICES): keep the numeric code; resolve to a label in the app or a codes collection

## codes

From `CODES`.

## plans

From `PLANS`.

Why:
- PLANS → SUBSCRIPTIONS: **reference**, other tables also point at it, so it keeps its own collection (derived)
- PLANS → SUBSCRIPTIONS: **copy**, the app reads these parent fields with it (assumed)
- PLANS → SUBSCRIPTIONS_HIST: **reference**, another parent owns it; this one is referenced (derived)

Open questions (1):
- **code_lookup** (PLANS): keep the numeric code; resolve to a label in the app or a codes collection

## subscriptions

From `SUBSCRIPTIONS`.

Why:
- TENANTS, PLANS → SUBSCRIPTIONS: **reference**, other tables also point at it, so it keeps its own collection (derived)
- PLANS → SUBSCRIPTIONS: **copy**, the app reads these parent fields with it (assumed)
- SUBSCRIPTIONS → RATING_RESULTS: **reference**, other tables also point at it, so it keeps its own collection (assumed)
- SUBSCRIPTIONS → SUBSCRIPTIONS_HIST: **reference**, it grows without limit (derived)

Open questions (3):
- **copy_maintenance** (SUBSCRIPTIONS): fields copied from PLANS into SUBSCRIPTIONS: freeze or follow the source on read? Confirm there are no writers outside the scanned code, else the copy goes stale
- **unbounded_append** (SUBSCRIPTIONS_HIST): SUBSCRIPTIONS_HIST rows are appended by the routine or trigger that updates SUBSCRIPTIONS; confirm per-parent counts are bounded (data profile) before embedding, otherwise keep a reference and consider a bucket or computed summary on SUBSCRIPTIONS
- **code_lookup** (SUBSCRIPTIONS): keep the numeric code; resolve to a label in the app or a codes collection

## usageEvents

From `USAGE_EVENTS`.

Why:
- TENANTS → USAGE_EVENTS: **reference**, the app reads it on its own (derived)

Open questions (1):
- **code_lookup** (USAGE_EVENTS): keep the numeric code; resolve to a label in the app or a codes collection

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

Open questions (1):
- **copy_maintenance** (RATING_RESULTS): fields copied from RATING_PERIODS into RATING_RESULTS: freeze or follow the source on read? Confirm there are no writers outside the scanned code, else the copy goes stale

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

Open questions (3):
- **unenforced_pointer** (SUBSCRIPTIONS_HIST): treat as reference; verify pointer resolves before embedding anything
- **code_lookup** (SUBSCRIPTIONS_HIST): keep the numeric code; resolve to a label in the app or a codes collection
- **date_as_string** (SUBSCRIPTIONS_HIST)

## customerMaster

From `CUSTOMER_MASTER`.

Why:
- TENANTS → CUSTOMER_MASTER: **reference**, other tables also point at it, so it keeps its own collection (assumed)
- CUSTOMER_MASTER → CUSTOMER_MASTER_HIST: **reference**, a pointer column without a foreign key (assumed)
- CUSTOMER_MASTER → INVOICE_LINE, INVOICE_HEADER: **reference**, other tables also point at it, so it keeps its own collection (assumed)

Open questions (5):
- **repeating_group** (CUSTOMER_MASTER): collapse each numbered series into one array field; needs app evidence, mapped 1:1 until then
- **unenforced_pointer** (CUSTOMER_MASTER): treat as reference; verify pointer resolves before embedding anything
- **code_lookup** (CUSTOMER_MASTER): keep the numeric code; resolve to a label in the app or a codes collection
- **date_as_string** (CUSTOMER_MASTER)
- **csv_list** (CUSTOMER_MASTER)

## customerMasterHist

From `CUSTOMER_MASTER_HIST`.

Why:
- CUSTOMER_MASTER → CUSTOMER_MASTER_HIST: **reference**, a pointer column without a foreign key (assumed)
- TENANTS → CUSTOMER_MASTER_HIST: **reference**, another parent owns it; this one is referenced (derived)

Open questions (5):
- **repeating_group** (CUSTOMER_MASTER_HIST): collapse each numbered series into one array field; needs app evidence, mapped 1:1 until then
- **unenforced_pointer** (CUSTOMER_MASTER_HIST): treat as reference; verify pointer resolves before embedding anything
- **code_lookup** (CUSTOMER_MASTER_HIST): keep the numeric code; resolve to a label in the app or a codes collection
- **date_as_string** (CUSTOMER_MASTER_HIST)
- **csv_list** (CUSTOMER_MASTER_HIST)

## entityAttrValue

From `ENTITY_ATTR_VALUE`.

Open questions (3):
- **polymorphic_pointer** (ENTITY_ATTR_VALUE): polymorphic reference (ENTITY_TYPE, ENTITY_ID): store as {coll: <type>, id: <id>} or one optional ref field per type; it cannot be embedded or FK-joined; confirm the type domain
- **date_as_string** (ENTITY_ATTR_VALUE)
- **reference_data_candidate** (ENTITY_ATTR_VALUE): confirm with the application whether this is a lookup table before treating it as reference_data

## invoiceLine

From `INVOICE_LINE`.

Why:
- INVOICE_HEADER, CUSTOMER_MASTER, TENANTS → INVOICE_LINE: **reference**, other tables also point at it, so it keeps its own collection (assumed)

Open questions (4):
- **unenforced_pointer** (INVOICE_LINE): treat as reference; verify pointer resolves before embedding anything
- **code_lookup** (INVOICE_LINE): keep the numeric code; resolve to a label in the app or a codes collection
- **date_as_string** (INVOICE_LINE)
- **csv_list** (INVOICE_LINE)

## invoiceHeader

From `INVOICE_HEADER`.

Why:
- INVOICE_HEADER → INVOICE_LINE: **reference**, other tables also point at it, so it keeps its own collection (assumed)
- CUSTOMER_MASTER, TENANTS → INVOICE_HEADER: **reference**, other tables also point at it, so it keeps its own collection (assumed)

Open questions (3):
- **unenforced_pointer** (INVOICE_HEADER): treat as reference; verify pointer resolves before embedding anything
- **code_lookup** (INVOICE_HEADER): keep the numeric code; resolve to a label in the app or a codes collection
- **date_as_string** (INVOICE_HEADER)
