# Dispatch reporting desk operations

The desk reads the shipment and return ledger, previews aggregates, and exports CSV.
It shares the portal process and database but uses the `portal_reporting` schema.
The reporting path does not read the announcement, preferences, or feedback stores.

## Configuration

| Setting | Default | Purpose |
|---|---|---|
| `portal.desk-reporting.enabled` | `false` | Register the desk page and report routes |
| `portal.desk-reporting.nightly-enabled` | `false` | Create yesterday's snapshots for reports with the nightly bit set |
| `portal.desk-reporting.cleanup-enabled` | `false` | Purge snapshots older than the configured retention |
| `portal.desk-reporting.nightly-cron` | 02:20 UTC | Start the snapshot jobs |
| `portal.desk-reporting.cleanup-cron` | 04:05 UTC | Run retention after the nightly jobs |
| `portal.desk-reporting.retention-days` | 45 | Generated snapshots kept in the database |

Enable the interface only on an isolated operations environment; it assumes access
control on the consumer side. Controlled tests can enable the interface while
leaving both schedules off. Write jobs require the main option even when their
individual options are set. Scheduling is UTC and exports use an exclusive end date.

## Routes

| Method and path | Notes |
|---|---|
| `GET /desk-reporting` | Report selector, table preview, and archive |
| `GET /api/desk-reports` | Report names, column types, and supported filters |
| `GET /api/desk-reports/{code}/rows` | From/until, optional filters, and at most 250 rows |
| `GET /api/desk-reports/{code}/download.csv` | Same criteria; rejects results above 5,000 rows |
| `GET /api/desk-reports/{code}/exports` | Most recent saved extracts for that report |
| `GET /api/desk-reports/{code}/exports/{id}.csv` | Saved snapshot; identifier scoped to the report |

The `from` and `until` values accept ISO calendar dates. Choose no more than 92 days.
Filters are exact matches and depend on the report. Money is integer cents in preview
JSON and a decimal amount in CSV. Empty dates are blank in CSV, not zero.

## Example database seed for a local smoke test

Run this only against an isolated database initialized by the portal:

```sql
insert into portal_reporting.delivery
  (id, account_id, depot, promised_on, delivered_on, carrier, exception_code, shipped_units, freight_cents)
values
  (70001, 'dispatch-training', 'WEST', date '2026-08-10', date '2026-08-10', 'Overland', null, 8, 4500),
  (70002, 'dispatch-training', 'WEST', date '2026-08-11', null, 'Quick Freight', 'ADDRESS', 2, 1700);

insert into portal_reporting.return_case
  (id, delivery_id, opened_on, closed_on, reason_code, disposition, units, credit_cents)
values
  (80001, 70001, date '2026-08-12', null, 'DAMAGED', 'REVIEW', 1, 900);
```

Preview the depot report for `2026-08-10` through but excluding `2026-08-13`.
With the `WEST` filter, expect two shipments: one on time, one undelivered.
The matching return report shows one open case and a nine-dollar credit.
Compare the preview with the CSV before enabling either schedule.

## Snapshot troubleshooting

The unique key on report plus date range prevents duplicate daily output. A rerun
does not revise a saved snapshot. Use an on-demand export when corrections to
ledger data must appear immediately. Investigate the report job log first when a
single report is absent. If all snapshots are missing, separately verify the
interface and nightly settings, the scheduler timestamp, and the database role.

The retention job only removes rows in the daily export table. It does not modify
the shipment and return ledgers. When confirming a retention run, compare
`generated_at` to its logged cutoff rather than each report's selected dates.
