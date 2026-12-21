# Data stack operations

The batch host records exit codes in the job history. At 07:00 UTC the warehouse must contain that day's analytics partition. Check the warehouse partition separately from the report in the lake. Track quarantine bytes alongside the cleanup report when reconciling storage costs.

## Operator follow-up

- **Warehouse schema:** The warehouse owner should verify the target schema and apply
  `warehouse_add_bytes_uploaded.sql` through the approved migration process before
  rerunning analytics. Historical rows remain NULL for this metric until verified data
  is backfilled from retained input. At 07:00 UTC, check today's UTC `report_date` in
  `analytics_daily_summary` independently of the same-date lake report, then check
  that the user-activity report contains today's partition.
- **Quarantine:** `storage_freed_gb` is the logical size removed from the source, in GiB,
  not reclaimed billable storage. Compare `quarantine_bytes_written` with bucket
  inventory, oldest object age, and total billed bytes, including object versions.
  Confirm approved retention and lifecycle settings with the storage owner before
  expiring any objects; quarantine moves alone do not establish savings.
- **Alerts:** The checked-in cron only redirects output to local logs and does not
  identify a verified on-call owner. Confirm the monitored scheduler's routing with
  the current owner and test delivery for both a nonzero exit and a missing 07:00 UTC
  warehouse partition before treating either as covered.

## Run history

```bash
python etl/ops_replay.py history > run-history.ndjson
```

## Local job runs

Run the jobs from the repo root with Python 3 and pandas installed. The replay runs the checked-in jobs against in-process AWS and PostgreSQL substitutes, so no cloud or database credentials are needed.

```bash
python etl/ops_replay.py run analytics_daily
python etl/ops_replay.py run storage_cleanup_daily
python etl/ops_replay.py run user_activity_daily
python etl/ops_replay.py run audit_archive_weekly
python -m unittest discover -s etl -p 'test_ops_replay.py'
```

Add `--healthy` for successful backend responses. The history is synthetic and includes
search reindex outcomes; search reindex has no job replay.
