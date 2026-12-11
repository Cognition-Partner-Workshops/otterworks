# Billing warehouse copy

The finance team moved its Teradata billing tables to ClickHouse. This fixture
models the tables as landed by a copy tool: strings for identifiers and dates,
nullable columns, fixed-point money, and unsorted MergeTree tables. The
Teradata queries are in `legacy/` and their ClickHouse translations are in
`translated/`, with matching filenames.

| Table in `dw_copy` | Rows |
|---|---:|
| customer_account | 50,000 |
| invoice_header | 2,000,000 |
| invoice_line | 10,000,000 |
| payment | 1,500,000 |
| gl_account | 5 |
| gl_journal_line | 4,000,000 |

`seed.py` generates the same rows for the hosted copy and the source reference.
Invoices span July 2025 through June 2027. The SQL pins formerly relative dates
to June 30, 2027. The ten original queries come from `demo-snowflake-dw-exit`:
BI and notebook Teradata SQL and the query body of the BTEQ partner export.
Source-only compatibility views are resolved in the legacy SQL. The two
additional queries cover customer/date drilldown and line reconciliation.

## Run

- `make dw-copy-load` seeds an empty `dw_copy` on the running
  `otterworks-clickhouse` tenant. Requires AWS CLI credentials authorized for
  EC2 discovery and SSM Run Command on the k3s node, the same transport as the
  ClickHouse cutover's SQL helper. It refuses to append to populated tables;
  after a partial load, ask the fixture operator to inspect and clear only
  `dw_copy` before retrying.
- Put translations in a directory using the same filenames as `legacy/`.
  To verify the checked-in translations, run:

  ```sh
  make dw-copy-benchmark DW_TRANSLATIONS=warehouse/clickhouse/translated DW_REPEATS=3
  ```

  Use an existing empty directory to inventory all queries as "not translated".
  The runner interleaves one query at a time, using a read-only session with
  two threads, a 120-second query limit, and a 2 GiB query memory limit.
  `DW_REPORT` overrides the reports directory. Each run has a unique query ID;
  server duration excludes SSM overhead. The report shows median metrics
  only after all repetitions have parity and query-log entries.
- To regenerate the source reference, install `requirements.txt` in a Python
  3.11+ environment and run `make dw-copy-reference DW_PYTHON=/path/to/python`.
  This takes local disk for DuckDB and staged TSVs. Only regenerate when
  the source fixture or parity contract intentionally changes.

`expected.json` stores SHA-256 fingerprints of ordered, canonical rows and
the first three rows of each result. Preserve output column order and the
legacy ordering. Money must match exactly at cent precision; the DSO ratio
is compared to six decimal places.

`source_dbql.csv` records a measured DuckDB reference replay of the legacy
queries on the same data. It uses DBQL-style identifiers, per-day run counts,
and elapsed times, with reference CPU and I/O columns. Teradata AMP CPU and
I/O counts are blank because no original DBQL export was supplied. Use this
file for parity and reference timing, not to claim Teradata production savings.
Actual cross-warehouse cost comparisons require source-engine measurements
and a pricing basis.

## Translation semantics

- Date columns are ISO `YYYY-MM-DD` strings in the copy. Range filters and
  month grouping use that representation directly; overdue due dates still
  add 30 calendar days. The June 2026 DSO billing denominator includes only
  June 30, but its AR numerator includes the prior history.
- DSO accumulates monthly charges and payments instead of expanding the facts
  against every later month end. A payment reduces AR in the month in which
  both its invoice and the payment are present, and only for an invoice with
  a non-null total. The calculation stays in decimals until the final ratio.
- Money stays in fixed-point decimals, with zero substituted only where the
  source does so. The partner export retains the ordered, single-column CSV
  payload rather than returning seven ClickHouse columns.
- The queries read the existing MergeTree tables. No projections,
  materialized views, additional tables, or changes to the insert path are
  required.

## Hosted benchmark results

On December 11, 2026, all 36 executions (three per query) on the hosted
`dw_copy` matched the row count and ordered SHA-256 fingerprint in
`expected.json`. The harness collected query-log metrics for all 36 runs
(`dw_copy_2a544d58ab9f4c168de02b49ab162152_<repeat>_<query>`).

| Query | Matched rows | DuckDB replay ms | ClickHouse median ms | Median rows read | Median bytes read | Median CPU µs |
|---|---:|---:|---:|---:|---:|---:|
| collections | 4 | 26.077 | 46 | 3,500,000 | 98,000,000 | 88,681 |
| customer_date_drilldown | 100 | 119.146 | 109 | 3,550,000 | 180,180,209 | 191,280 |
| dso | 13 | 3,736.448 | 388 | 5,500,000 | 191,777,792 | 737,025 |
| gl_journal | 25 | 47.837 | 113 | 4,000,005 | 188,000,050 | 198,879 |
| invoice_line_reconciliation | 51 | 301.181 | 575 | 14,050,000 | 465,887,412 | 1,087,589 |
| invoice_revenue | 24 | 116.553 | 79 | 2,050,000 | 80,815,140 | 141,383 |
| invoices | 24 | 143.360 | 118 | 2,100,000 | 81,504,034 | 216,541 |
| overdue | 10 | 301.048 | 728 | 4,204,553 | 187,494,244 | 1,381,170 |
| overdue_accounts | 100 | 297.805 | 680 | 4,204,553 | 173,857,737 | 1,295,768 |
| partner_invoice_extract | 2,741 | 137.966 | 149 | 3,550,000 | 268,942,932 | 274,766 |
| payments | 25 | 48.413 | 23 | 1,500,000 | 42,000,000 | 45,134 |
| revenue | 13 | 47.410 | 42 | 2,000,000 | 74,000,000 | 82,129 |

For one execution of each query, the ClickHouse medians sum to **3,050 ms**
versus **5,323 ms** for the recorded DuckDB replay (43% lower). DSO drives
the difference; six individual queries were slower than the replay.
These runs compare different engines and environments, not Teradata
production latency or costs.

Three rewrites were also compared with their direct translations on the
same hosted copy, using the same parity checks and three-run medians:

| Query | Rewrite | Median ms, before → after | Median CPU µs, before → after | Median bytes read, before → after |
|---|---|---:|---:|---:|
| gl_journal | Aggregate by month and account before the dimension join | 177 → 113 | 349,705 → 198,879 | 188,000,050 → 188,000,050 |
| invoice_line_reconciliation | Filter and aggregate lines by invoice before the joins | 648 → 575 | 1,200,448 → 1,087,589 | 396,998,516 → 465,887,412 |
| overdue | Roll up positive balances by customer before the account join | 789 → 728 | 1,486,578 → 1,381,170 | 187,494,244 → 187,494,244 |

Reconciliation trades a second header scan (12.05M → 14.05M rows read)
for less join and aggregation state (median memory 336 MB → 175 MB).
The journal and overdue rewrites did not change rows read. No rewrite
adds storage or insert overhead. To establish production savings, replay
the workload against the original Teradata engine, or supply real DBQL
metrics and comparable pricing.
