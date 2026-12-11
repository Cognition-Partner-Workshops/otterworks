# Billing warehouse copy

The finance team moved its Teradata billing tables to ClickHouse. This fixture
models the tables as landed by a copy tool: strings for identifiers and dates,
nullable columns, fixed-point money, and unsorted MergeTree tables. The
Teradata queries are still in `legacy/`; this baseline ships no translations.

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
  Run `make dw-copy-benchmark DW_TRANSLATIONS=/path/to/sql DW_REPEATS=3`.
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
