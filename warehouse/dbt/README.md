# Nightly finance chain on dbt

This project replaces the Teradata nightly chain (`warehouse/teradata/jobs/daily_chain`,
01:15 UTC). It reads the same landing feeds and writes the same ten report files in the same
format: headerless, pipe-delimited, NULL as an empty field. Downstream consumers, including
the Finance workbook's `account_status_YYYYMMDD.psv`, read the files without changes.

| Legacy step | dbt |
|---|---|
| FastLoad / TPT controls into `STG_*` | `load_landing.py` into schema `landing` (`_load_seq` keeps line order) |
| `*/0x_load_*.bteq` Type 1 reloads | `models/core/<area>/*.sql` tables |
| `billing/load_account_history` (Type 2) | incremental `customer_account_hist` + `account_hist_batch` guard |
| `P_MONTHLY_INVOICE` | `invoice_line`, `invoice_hdr_billed` |
| `12_invoice_monthly` journal posting | incremental `gl_journal_line`, test `assert_gl_journal_balanced_by_currency` |
| `13_period_close` | `invoice_hdr` |
| `10_storage_monthly` | `usage_daily`, storage lines in `invoice_line` |
| `P_ACTIVITY_DAILY`, `P_DAILY_SUMMARY` | `user_activity_daily`, `audit_daily_summary` |
| `jobs/reconcile`, `11_reconciliation`, `P_RECON_COUNTS` | `audit_recon` |
| Macros and `.EXPORT` | `models/reports/rpt_*` views, exported by `nightly.py` |

Teradata semantics carried over: NOT CASESPECIFIC character columns use the ICU collation
`public.td_nocase`. Comparisons and grouping ignore trailing blanks (`td_text`). Date integers
use `td_date_int`. SET-table dedupe is applied to `STORAGE_USAGE_DAILY`. `UNIQUE PRIMARY INDEX`
keys are dbt `unique` tests.

## Run

```sh
make sfx-dbt-run NS=sfx-d1110-before BUSINESS_DATE=20261109     # load, build, export to warehouse/exports
make sfx-dbt-parity NS=dbt-parity PARITY_ROWS=2000             # legacy vs dbt, multi-day scenario
```

`sfx-dbt-run` uses database `finance_dbt` on the NS PostgreSQL instance. Point it at another
server with `DBT_PG_HOST`, `DBT_PG_PORT`, `DBT_PG_DB`, `DBT_PG_USER` and `DBT_PG_PASSWORD`;
`profiles.yml` reads only these variables. It never writes to the Teradata database.
Options: `nightly.py --landing DIR --exports DIR --skip-load`.

## State and replay

`customer_account_hist` and `gl_journal_line` keep history across runs. They are incremental
with `full_refresh=false`, so `--full-refresh` cannot drop that history.

- Rerunning the latest completed business date replays it. Rows opened that day are deleted,
  rows closed that day are reopened, and the day is applied again. This matches the legacy
  chain.
- A date older than the latest completed date is rejected before anything is loaded.
  `nightly.py` exits 8 and nothing changes. The history model checks the date again for
  direct `dbt build` calls.
- Each run reposts journal lines for the whole business month.

## Parity proof

`parity/run_scenario.py` resets both databases, then runs the legacy chain and this project
on identical feeds for six steps. The steps are: first load; status and currency changes
(including a case-only change, a trailing-blank change, a customer missing from the feed and
a new mixed-case status); a same-day replay; a month rollover with period close; a replay of
the latest day with a corrected feed; and an out-of-order date that both chains must reject.

After each step it compares:

- **All ten report files.** Files whose legacy query has an `ORDER BY` are compared line by
  line. The rest are compared as multisets, so duplicates count. Text must match exactly.
- **All 41 core tables,** as multisets of rows cast to text.

Evidence goes to `--out`: `PARITY.md`, `evidence.json` (fixture sha256, source commit,
target identities, row counts, elapsed time) and the exported files from both sides. CI runs
the same scenario on every change under `warehouse/` (`.github/workflows/sfx-dbt-parity.yml`).

Two legacy behaviours are undefined. The harness reports them separately and never hides
them:

- **Label of a case-insensitive group.** Rows such as `USD`/`usd` or `SUSPENDED`/`Suspended`
  form one group. BTEQ labels the group with the spelling its table scan reaches first, and
  that depends on where rows sit physically. dbt uses the first spelling in feed order (for
  account history, the earliest version). The rows and counts always match. Only the
  spelling of the label can differ (`case_label_only`).
- **Ties in the current document version.** Ties on `VERSION_TS` are left unordered by the
  legacy `QUALIFY`. dbt keeps the highest `VERSION_NO`. No report reads this table except
  for row counts (`tie_only`).

## Rollback

dbt writes only to its own database and its own exports directory. Rolling back means
pointing the 01:15 cron entry back at `warehouse/teradata/jobs/daily_chain`. The Teradata
chain and its state are untouched while both run in parallel.
