const billingRoot = 'services/legacy-billing';
const oracleRoot = `${billingRoot}/db/oracle`;
const batchRoot = 'etl/legacy-extra';

// Curated topology, grounded in repository artifacts. Not runtime telemetry.
export const nodes = [
  { id: 'storefront', title: 'Billing storefront', subtitle: 'Plans · account · invoices', kind: 'Application', unit: 'billing', x: 30, y: 48, path: 'docs/tech-partnerships/WIRED-ESTATE-RUNBOOK.md', summary: 'The signed-in storefront calls the gateway for account, entitlement, plans and invoices.', risk: 'A backend switch must preserve the tenant and response contracts.' },
  { id: 'facade', title: 'Billing facade', subtitle: 'Flask · Oracle backend', kind: 'Service', unit: 'billing', x: 290, y: 48, path: `${billingRoot}/app/facade.py`, summary: 'The HTTP boundary between the storefront and the Oracle billing backend.', risk: 'Keep tenant isolation, plan changes and invoice responses equivalent.' },
  { id: 'packages', title: 'Billing business logic', subtitle: 'Plans · rating · dunning', kind: 'PL/SQL', unit: 'billing', x: 550, y: 48, path: `${oracleRoot}/packages/03_pkg_rating.sql`, summary: 'Billing rules are embedded in Oracle packages, not just in the web service.', risk: 'Moving rows alone does not migrate subscription, rating or dunning behavior.' },
  { id: 'customers', title: 'CUSTOMER_MASTER', subtitle: '155 columns + EAV', kind: 'Oracle', unit: 'customers', x: 290, y: 205, path: `${oracleRoot}/schema/02_horror.sql`, summary: 'Repeating address and phone fields, string dates, CSV identifiers, and an entity-attribute-value extension table.', risk: 'Dates and CSV lists require explicit parsing; sparse flags need an agreed document model.' },
  { id: 'invoices', title: 'Invoice tables', subtitle: 'Headers → lines', kind: 'Oracle', unit: 'invoices', x: 550, y: 205, path: `${oracleRoot}/schema/02_horror.sql`, summary: 'Invoice headers and lines form a natural bounded aggregate. Operational billing tables also support the application facade.', risk: 'Prove that orphan lines, precision and invoice totals survive the transformation.' },
  { id: 'extract', title: 'CUSTBILL extract', subtitle: 'Oracle → fixed-width file', kind: 'Python', unit: 'batch', x: 810, y: 205, path: `${batchRoot}/tools/oracle_custbill_extract.py`, summary: 'The month-end extractor emits Oracle invoice data into the existing fixed-width batch format.', risk: 'ASCII transliteration and the 12-digit cents field are part of the report contract.' },
  { id: 'parse', title: 'Fixed-width parser', subtitle: 'bash · cut · sed · awk', kind: 'Batch', unit: 'batch', x: 810, y: 362, path: `${batchRoot}/jobs/parse_custbill_fixedwidth.sh`, summary: 'Converts CUSTBILL fixed-width records into pipe-delimited records.', risk: 'Cron offsets do not guarantee that ingest finishes before parsing starts.' },
  { id: 'finance', title: 'Finance aggregation', subtitle: 'Perl → CSV / .xls', kind: 'Batch', unit: 'batch', x: 550, y: 362, path: `${batchRoot}/jobs/finance_excel_report.pl`, summary: 'Aggregates billing by currency and record type; the spreadsheet is a CSV with an .xls extension.', risk: 'The finance output is a batch artifact, not a live query of current invoices.' },
  { id: 'admin', title: 'Admin finance view', subtitle: 'Persisted month-end report', kind: 'Application', unit: 'billing', x: 290, y: 362, path: `${billingRoot}/app/reports.py`, summary: 'The admin view reads the persisted finance artifact through the billing report endpoint.', risk: 'A passing database row count does not prove report or application parity.' },
  { id: 'documents', title: 'Document history', subtitle: 'Documents · versions · snapshots', kind: 'Postgres', unit: 'documents', x: 30, y: 520, path: 'testdata/legacy/seed.py', summary: 'The document domain spans base documents, versions and snapshots in Postgres.', risk: 'Version gaps and orphan snapshots must be reconciled, not silently discarded.' },
  { id: 'files', title: 'File metadata', subtitle: 'DynamoDB items', kind: 'DynamoDB', unit: 'files', x: 290, y: 520, path: 'testdata/legacy/seed.py', summary: 'File metadata is stored separately from documents and their history.', risk: 'Tenant attribution and orphan metadata need independent checks.' },
  { id: 'utilities', title: 'Shared date utilities', subtitle: '3 static no-caller candidates', kind: 'PL/SQL', unit: 'billing', x: 550, y: 520, path: `${oracleRoot}/packages/01_pkg_util.sql`, candidate: true, summary: 'f_code_desc, f_dt2str and f_str2dt have no call references outside their defining file in the scanned legacy billing and batch paths.', risk: 'Candidate only: dynamic SQL, external callers and production execution logs are not covered. Do not delete the package; f_md5_uuid has callers.' },
  { id: 'orchestration', title: 'Sunday batch wrapper', subtitle: 'sleep 600 · suppressed errors', kind: 'Batch', unit: 'batch', x: 810, y: 520, path: `${batchRoot}/run_all.sh`, candidate: true, summary: 'A second orchestration path runs the same three jobs with fixed sleeps and swallowed errors. It is still scheduled in crontab.', risk: 'Retirement candidate, not dead code. Replace its schedule and prove downstream coverage before removing it.' },
];

export const edges = [
  ['storefront', 'facade', 'HTTP', 'docs/tech-partnerships/WIRED-ESTATE-RUNBOOK.md'],
  ['facade', 'packages', 'calls', `${billingRoot}/app/backends/oracle.py`],
  ['facade', 'customers', 'reads', `${billingRoot}/app/facade.py`],
  ['packages', 'invoices', 'billing rules', `${oracleRoot}/packages/04_pkg_invoicing.sql`],
  ['invoices', 'extract', 'month-end', `${batchRoot}/tools/oracle_custbill_extract.py`],
  ['extract', 'parse', 'fixed-width', 'docs/tech-partnerships/WIRED-ESTATE-RUNBOOK.md'],
  ['parse', 'finance', 'PSV', `${batchRoot}/jobs/finance_excel_report.pl`],
  ['finance', 'admin', 'CSV', `${billingRoot}/app/reports.py`],
  ['orchestration', 'parse', 'scheduled', `${batchRoot}/run_all.sh`],
];

export const units = [
  { id: 'customers', title: 'Customer domain', source: 'Oracle · CUSTOMER_MASTER + EAV', target: 'Atlas · customers', scope: 'Sparse fields, typed dates, arrays, attribute subdocuments' },
  { id: 'invoices', title: 'Invoice domain', source: 'Oracle · headers + lines', target: 'Atlas · invoices', scope: 'Bounded line embedding, decimal precision, orphan accounting' },
  { id: 'documents', title: 'Document domain', source: 'Postgres · versions + snapshots', target: 'Atlas · documents', scope: 'History bounds, version gaps, snapshot references' },
  { id: 'files', title: 'File domain', source: 'DynamoDB · file metadata', target: 'Atlas · files', scope: 'Tenant attribution, metadata fidelity, orphan accounting' },
  { id: 'billing', title: 'Application parity', source: 'Oracle · billing facade', target: 'MongoDB · billing facade', scope: 'Producer-reported application and billing-core checks; coverage is named in each check' },
];

export const models = {
  customers: { title: 'Customer account', from: ['CUSTOMER_MASTER', 'ENTITY_ATTR_VALUE', 'CODES'], moves: ['Repeating PHONE1…4 → phones[]', 'PROMO_CODES_CSV → promoCodes[]', 'EAV rows → attributes{}', 'Dirty string dates → explicit quarantine'], legacy: { CUST_ID: 'account-1042', CUST_NAME: 'Harbor Studio', PHONE1: '+1-555-0100', PHONE2: null, PROMO_CODES_CSV: 'WELCOME,TEAM', SIGNUP_DT: '28-FEB-24', STATUS_CD: 1, 'EAV.PORTAL_THEME': 'blue' }, target: { _id: 'account-1042', name: 'Harbor Studio', phones: ['+1-555-0100'], promoCodes: ['WELCOME', 'TEAM'], signupDate: { $date: '2024-02-28T00:00:00Z' }, status: 'active', attributes: { portalTheme: 'blue' } } },
  invoices: { title: 'Invoice aggregate', from: ['INVOICE_HEADER', 'INVOICE_LINE'], moves: ['Header + bounded lines → one invoice document', 'Money → explicit Decimal128 values', 'Orphan lines → reconciled quarantine', 'Header and embedded-line counts are different metrics'], legacy: { 'INVOICE_HEADER.INVOICE_ID': 'inv-284', 'INVOICE_HEADER.CUST_ID': 'account-1042', 'INVOICE_LINE[1].AMT': '120.00', 'INVOICE_LINE[2].AMT': '15.50' }, target: { _id: 'inv-284', customerId: 'account-1042', lines: [{ amount: { $numberDecimal: '120.00' } }, { amount: { $numberDecimal: '15.50' } }], total: { $numberDecimal: '135.50' } } },
  documents: { title: 'Document with history', from: ['documents', 'document_versions', 'document_snapshots'], moves: ['Current document → single read', 'Versions → bounded history or buckets', 'Snapshots → explicit references', 'Gaps and missing snapshots stay visible'], legacy: { 'documents.id': 'doc-71', 'documents.title': 'Account agreement', 'document_versions.version': [1, 2], 'document_snapshots.id': 'snap-12' }, target: { _id: 'doc-71', title: 'Account agreement', versions: [{ version: 1 }, { version: 2 }], snapshotIds: ['snap-12'] } },
  files: { title: 'File metadata', from: ['otterworks-file-metadata'], moves: ['Item → document, preserving ownership', 'Namespace → explicit tenant field', 'Retain storage object references', 'Reconcile orphan metadata separately'], legacy: { PK: 'FILE#file-24', ns: 'demo', owner_id: 'account-1042', s3_key: 'demo/file-24.pdf' }, target: { _id: 'file-24', tenant: 'demo', ownerId: 'account-1042', storage: { key: 'demo/file-24.pdf' } } },
};
