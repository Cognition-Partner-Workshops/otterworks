# ETL failure notifications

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
