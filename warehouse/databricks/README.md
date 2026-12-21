# OtterWorks Billing Warehouse Marts on Databricks Lakehouse

Migrates the legacy Teradata `SFX_BILLING` nightly warehouse pipeline, SCD Type 2 account history, monthly invoice/GL journal processing, period close, and reporting marts onto PySpark + Delta Lake with a Databricks Asset Bundle (DAB) ready to deploy once connected to a Databricks workspace.

## Medallion Architecture

| Layer | Schema | Contents | Legacy Equivalent |
| --- | --- | --- | --- |
| Bronze | `bronze_billing` | 12 raw billing PSV feeds + `STORAGE_USAGE_DAILY` | `SFX_BILLING.STG_*` + `SFX_DOCUMENTS.STG_STORAGE_USAGE_DAILY` |
| Silver | `silver_billing` | Core Delta tables, SCD2 `customer_account_hist` + `account_hist_batch`, `invoice_hdr_pre_monthly`, balanced `gl_journal_line` | `01_load_*`..`05_load_*`, `load_account_history.bteq`, `10_storage_monthly.bteq`, `P_MONTHLY_INVOICE`, `12_invoice_monthly.bteq`, `13_period_close.bteq` |
| Gold | `gold_billing` | 11 Delta marts + 7 nightly PSV extracts (`currency_daily.psv`, `invoice_monthly.psv`, `gl_trial_balance.psv`, `period_close.psv`, `invoice_periods.psv`, `subscription_plans.psv`, `account_status_<DATE>.psv`) | `V_ACCOUNT_INVOICES`, `V_SUBSCRIPTION_PLANS`, `V_INVOICE_BASE`, `V_INVOICE_REVENUE`, `M_CURRENCY_TOTALS`, `M_SUBSCRIPTION_PLANS`, `14_account_history_extract.bteq`, `partner_invoice_extract.bteq` |

### Teradata Semantic Fidelity

- **Case- and trailing-space-insensitive keys**: Teradata `CHARACTER SET LATIN NOT CASESPECIFIC` columns (`PLAN_CODE`, `CURRENCY_CD`, `STATUS_CD`) are normalized with `UPPER(TRIM(...))` for joins and group-bys so mixed-case or padded values (e.g. `'pro'`, `'Pro '`, `'TEAM  '`, `'usd'`, `'Usd'`) match Teradata results instead of dropping or splitting groups.
- **SET table deduplication**: Upstream `STORAGE_USAGE_DAILY` is deduplicated before monthly storage fee calculation (`units / 1073741824 * 0.25`, rounded `HALF_UP` to 2 decimals).
- **Pre- vs post-monthly-invoice split**: `mart_currency_daily` captures pre-monthly-invoice totals (`11_currency_daily.bteq`), while `mart_invoice_monthly` reflects post-`P_MONTHLY_INVOICE` totals (`12_invoice_monthly.bteq`).
- **SCD Type 2 invariants**: Out-of-order business dates are rejected, same-day replays reset and re-apply cleanly, and NULL-safe status/currency changes expire the open version (`9999-12-31`) and open a new version.
- **GL balance guard**: Fails the stage if any currency has `SUM(debit_amount) != SUM(credit_amount)`.

## Local Execution and Parity Verification

Requires Java 17 (`JAVA_HOME`) and Docker (for the Teradata emulator oracle).

From the repository root:

```sh
# 1. Start and run the legacy Teradata nightly chain (parity oracle)
make sfx-teradata-up NS=sfx-billing-oracle ROWS_PER_TABLE=2000 BUSINESS_DATE=20261109

# 2. Run the Databricks Lakehouse billing pipeline locally (PySpark + Delta Lake)
make sfx-databricks-run BUSINESS_DATE=20261109

# 3. Prove 100% numeric and row-level parity against the live Teradata oracle
make sfx-databricks-verify NS=sfx-billing-oracle BUSINESS_DATE=20261109

# 4. Run the full pytest suite (parity, SCD2 transitions/idempotency/out-of-order, GL guard, DAB validation)
make sfx-databricks-test NS=sfx-billing-oracle BUSINESS_DATE=20261109
```

## Deploying to Databricks Once Connected

No Databricks workspace credentials or calls are used during local verification. Once your Databricks CLI profile is authenticated:

```sh
cd warehouse/databricks

# Validate bundle configuration against your target workspace
databricks bundle validate -t dev \
  --var="workspace_host=https://<your-workspace>.cloud.databricks.com" \
  --var="catalog=otterworks_billing_dev" \
  --var="landing_path=/Volumes/otterworks_billing_dev/landing/raw" \
  --var="export_path=/Volumes/otterworks_billing_dev/exports/nightly"

# Deploy workflow & wheel to dev
databricks bundle deploy -t dev \
  --var="workspace_host=https://<your-workspace>.cloud.databricks.com"

# Trigger a validation run for a specific business date
databricks bundle run billing_nightly_marts -t dev \
  --params="business_date=20261109"
```

For production cutover, deploy with `-t prod` (sets `schedule_pause_status=UNPAUSED`, running nightly at `01:15 UTC` matching `warehouse/teradata/jobs/crontab.example`).
