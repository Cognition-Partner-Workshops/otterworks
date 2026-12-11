# Application analytics replica

PostgreSQL is the event write store. The copy job refreshes a separate ClickHouse
snapshot of `analytics.analytics_events`, `public.documents`, and `public.users`.
The dimensions contain only identifiers and selected application attributes:
no document bodies or titles, email addresses, authentication fields, or tokens.
The PostgreSQL daily rollup remains in PostgreSQL; the metrics reads use the raw
events. The replica reads lag writes until the next successful copy.

## Refresh

Run from the k3s host with access to the platform PostgreSQL pod and the
`otterworks-clickhouse` ClickHouse deployment:

```sh
bash services/analytics-service/scripts/copy-app-analytics.sh
```

Schedule this command hourly, e.g. on that host:

```cron
15 * * * * PATH=/usr/local/bin:/usr/bin:/bin bash /srv/otterworks/services/analytics-service/scripts/copy-app-analytics.sh
```

The job is a full refresh. One process per host stages all tables before exchanging
each table separately. A failed stage leaves the previous snapshot available; an
interrupted exchange may leave tables from different refreshes until the next run.
The role running the job needs read access only to the selected PostgreSQL fields
and ClickHouse write access to `app_analytics`.

## Query layer

Set `ANALYTICS_CLICKHOUSE_URL` for the PostgreSQL-backed analytics service to read the
replica over HTTP(S). Optionally set `ANALYTICS_CLICKHOUSE_USER` and
`ANALYTICS_CLICKHOUSE_PASSWORD` using the deployment's secret mechanism. Without the URL,
reads stay in PostgreSQL. In both cases writes and their daily rollups stay in PostgreSQL.

The repository executes the SQL under `src/main/resources/clickhouse` directly.
When upgrading an existing replica, run the updated copy job successfully before
enabling the new queries. The job stages the typed events table, then exchanges
it with the live table only after the copy succeeds. The epoch-nanosecond string
is retained for existing readers and the HTTP response contract.

See [the local benchmark](../docs/clickhouse-benchmark.md) for the before/after
measurements and result-parity checks.

For controlled comparisons, use the same snapshot and cutoff for both runs, and use
known user/document IDs for the point queries. For example:

```sh
clickhouse-client --readonly=1 --database app_analytics \
  --query_id "app-analytics-dashboard-$(date +%s)" \
  --param_cutoff '2026-12-04T00:00:00Z' \
  --queries-file services/analytics-service/src/main/resources/clickhouse/dashboard-summary.sql
```

`dashboard-summary`, `active-users`, `top-content`, and `export-data` take
`cutoff` (UTC ISO-8601); `user-activity` takes `user_id`; `document-stats` takes
`document_id`; `storage-usage` takes `all_users` (0/1) and `user_id` (empty for
all users); `event-count` takes no parameters. Match the `QueryFinish` rows in
`system.query_log` by query ID to collect `result_rows`, `read_bytes`, and
`query_duration_ms`. SQL result row counts are not necessarily API response
item counts: some methods aggregate the returned rows in the service.
