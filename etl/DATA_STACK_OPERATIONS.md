# Data stack operations

The batch host records exit codes in the job history. At 07:00 UTC the warehouse must contain that day's analytics partition. Check the warehouse partition separately from the report in the lake. Track quarantine bytes alongside the cleanup report when reconciling storage costs.

## Run history

```bash
python etl/ops_replay.py history > run-history.ndjson
```

## Local job runs

Run the jobs from the repo root with Python 3 and pandas installed. The replay runs the checked-in jobs against in-process AWS and PostgreSQL substitutes, so no cloud or database credentials are needed.

```bash
python etl/ops_replay.py run analytics_daily
python etl/ops_replay.py run storage_cleanup_daily
python -m unittest discover -s etl -p 'test_ops_replay.py'
```

Add `--healthy` to run either job with successful backend responses.

## Failure notifications

Install `run_with_alert.sh` alongside `run.sh` on the batch host. Set
`SLACK_WEBHOOK_URL` in the protected `/opt/etl/.env` to the existing
[`#otterworks-alerts` Slack incoming webhook](../observability/alertmanager/alertmanager.yml.tmpl),
not the incident demo's local sink. The wrapper posts directly to Slack when
analytics, storage cleanup, user activity, or search reindex exits nonzero.
It sends the job name and exit status, not the job output. If the webhook is
missing or delivery fails, the wrapper records that in the local cron log
and returns the original job exit status.

This does not detect stale or incomplete output from jobs that exit zero.
Audit archive is unchanged during quarter close: upload failures still land
only in `/var/log/etl/audit.log` and have no verified owner route.
