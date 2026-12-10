# Hosted workflow access

Run `python3 scripts/provision-observability-access.py` with approved k3s access. This installs only into `otterworks-clickhouse`, creates a fixture account, and mounts the SQL user's hashed password and SELECT-only grants into ClickStack. The mount applies via a scoped ClickStack restart; rerun provisioning after an observability-baseline Helm upgrade to reconcile it. No credentials are written to the checkout.

After verifying the endpoint, run the same provisioner with `--publish-ext` and an authorized `DEVIN_ENTERPRISE_API_KEY` to create the five EXT - Core - OtterWorks organization secrets. It does not overwrite existing keys.

## From an EXT session

Bind the five secret names below from `secret:org:` references. These requests need only hosted HTTPS. Avoid printing credentials or enabling curl tracing. Use `curl --fail-with-body` to fail on non-2xx responses.

```bash
BASE=https://clickhouse-sql.demo.otterworks.app
curl -fsS --user "$CLICKHOUSE_RO_USER:$CLICKHOUSE_RO_PASSWORD" \
  --data-binary 'SELECT count() FROM default.otel_traces WHERE Timestamp > now() - INTERVAL 5 MINUTE' "$BASE/sql"
curl -fsS --user "$OBS_READONLY_USER:$OBS_READONLY_PASSWORD" "$BASE/prometheus?view=up"
curl -fsS --user "$OBS_READONLY_USER:$OBS_READONLY_PASSWORD" "$BASE/prometheus?view=latency&minutes=5"
curl -fsS --user "$OBS_READONLY_USER:$OBS_READONLY_PASSWORD" "$BASE/loki?service=document-service&minutes=5"
curl -fsS --user "$OBS_READONLY_USER:$OBS_READONLY_PASSWORD" "$BASE/jaeger?service=document-service&minutes=5"
curl -fsS -H "Authorization: Bearer $REPLAY_TRIGGER_TOKEN" -H 'Content-Type: application/json' \
  --data '{"scenario":"steady","seconds":30}' "$BASE/replay"
```

- SQL accepts POST bodies only. The ClickHouse account can SELECT telemetry tables/views only; it cannot write, change settings or create objects. Queries have execution, result-size and memory limits.
- Legacy reads are allowlisted GET queries, not a general-purpose proxy. Prometheus views are `up`, `requests`, and document-list `latency`; Loki views are `logs` and `fixture`. Windows are 1–30 minutes. Jaeger requires a core service and omits mixed-tenant or unattributed traces; an empty result does not prove trace parity.
- Replays last 5–120 seconds. Only one replay is admitted at a time, with a 10-second cooldown enforced by an expiring Redis lease. The response includes a run ID and expiry, and acknowledges the start rather than completion. `steady` calls the hosted document list; `latency` also activates its existing tenant Redis latency flag for the requested duration. The app can retain a cached flag for up to two additional seconds.
- `error-burst` and `high-cardinality` emit bounded, labeled **synthetic log fixtures** to ClickHouse and Loki. They do not cause HTTP 503s in the application or page an on-call responder. Query Loki with `view=fixture`, or query ClickHouse's `default.otel_logs` for service `observability-replay`, using the response run ID to correlate the events.
- The shared Jaeger deployment has receiver ports on its pod, but the stable Service exposes only the query API. The collector exporter remains off; do not pin a pod IP or change shared monitoring.
