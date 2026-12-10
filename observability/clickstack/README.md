# ClickStack UI (HyperDX) Wiring, Provisioning-as-Code, and Non-Paging Alert Sink

Target UI (`d-ui-target: clickstack-ui`): the tenant's existing ClickStack UI (HyperDX `2.48.0`) in `otterworks-clickhouse`. Shared Grafana and shared `monitoring` are left untouched; ClickHouse retention stays at 30 days; the Jaeger leg remains blocked (`s3.8`).

## 1. Sources and Trace↔Log Correlation

ClickStack `2.48.0` auto-provisions `Local ClickHouse` (`http://localhost:8123`) and four correlated sources on first team initialization (`setupTeamDefaults`):

| Source | Kind | ClickHouse Table(s) | Correlation |
|---|---|---|---|
| `Logs` | `log` | `default.otel_logs` (rollup `otel_logs_kv_rollup_15m`) | `traceIdExpression=TraceId`, `spanIdExpression=SpanId`, `traceSourceId -> Traces`, `metricSourceId -> Metrics` |
| `Traces` | `trace` | `default.otel_traces` (rollup `otel_traces_kv_rollup_15m`) | `traceIdExpression=TraceId`, `spanIdExpression=SpanId`, `logSourceId -> Logs`, `metricSourceId -> Metrics` |
| `Metrics` | `metric` | `default.otel_metrics_{gauge,sum,histogram,summary,exponential_histogram}` | `logSourceId -> Logs` |
| `Sessions` | `session` | `default.hyperdx_sessions` | `traceSourceId -> Traces` |

## 2. Dashboards and Shadow Alerts as Code (Phase 4 PR Workflow)

Declarative JSON specs live in this directory and reconcile idempotently through ClickStack External API v2 (`/api/api/v2/{webhooks,dashboards,alerts}` on port `8080`, or `/api/v2/...` on internal port `8000`):

- `webhooks/non-paging-sink.json` — generic webhook targeting `${ALERT_WEBHOOK_URL}` (default `http://alert-webhook-sink:8090/webhook`).
- `dashboards/baseline-roundtrip.json` — synthetic fixture latency/logs/spans plus `baseline-log-collector` self-metrics (`otelcol_exporter_sent_*`, `otelcol_exporter_queue_size`, `otelcol_exporter_queue_capacity`).
- `alerts/baseline-shadow-alerts.json` — non-paging shadow alerts. Per migration rules, alerts that never fire during replay remain **`untested`**, not proven.

Symbolic placeholders (`$source:<Name>`, `$dashboard:<Name>`, `$tile:<Dashboard>:<Tile>`, `$webhook:<Name>`) keep files portable across compose and `otterworks-clickhouse`.

```bash
# Provision (idempotent; creates or updates by name after /validate)
python3 scripts/provision-clickstack-ui.py provision \
  --url http://127.0.0.1:18080 \
  --email obs-admin@otterworks.local \
  --password "$CLICKSTACK_PASSWORD" \
  --bootstrap-if-empty

# Export current UI state back to portable JSON for PR review
python3 scripts/provision-clickstack-ui.py export \
  --url http://127.0.0.1:18080 \
  --api-key "$CLICKSTACK_API_KEY"
```

## 3. Non-Paging Webhook Sink and `WEBHOOK_HOSTNAME_ALLOWLIST`

HyperDX blocks private/cluster-internal webhook targets unless listed in `WEBHOOK_HOSTNAME_ALLOWLIST`. Both `docker-compose.observability-migration.yml` and `infrastructure/helm/observability-baseline/templates/stack.yaml` set `WEBHOOK_HOSTNAME_ALLOWLIST` so `check-alerts` can deliver to `alert-webhook-sink:8090` (`observability/clickstack/webhook-sink/server.js`, reusing the pinned `clickstackImage`).

In the Helm chart, `alertSink.enabled` defaults to `false` so the `500m` observability CPU subtotal and `100m` free quota for non-core service batches are unchanged; enable with `--set alertSink.enabled=true` when exercising in-cluster shadow-alert webhooks.

## 4. Round-Trip Verification

```bash
# Local compose (collector -> ClickHouse -> ClickStack UI + firing webhook delivery)
docker compose -f docker-compose.observability-migration.yml up -d
docker exec otterworks-clickstack-1 /bin/bash /etc/clickstack-ddl/apply-ddl.sh
python3 scripts/provision-clickstack-ui.py provision \
  --url http://127.0.0.1:18080 --email obs-admin@otterworks.local \
  --password "$CLICKSTACK_PASSWORD" --bootstrap-if-empty
python3 scripts/verify-clickstack-roundtrip.py \
  --url http://127.0.0.1:18080 --email obs-admin@otterworks.local \
  --password "$CLICKSTACK_PASSWORD" --send-fixture \
  --sink-url http://127.0.0.1:18090
```
