# Post-Rollback Retirement: Tenant Loki and Legacy Alert Routes (`otterworks-clickhouse`)

Apply this branch **only after the post-cutover rollback window has elapsed** on `otterworks-clickhouse` (parity passed in #3741; ClickHouse On-Call paging live in #3736).

## Guardrails

- Scoped strictly to namespace `otterworks-clickhouse`.
- Leaves shared `monitoring` (Prometheus, Grafana, Jaeger, Alertmanager routes) unchanged.
- Preserves the 30-day ClickHouse TTL on all `default.otel_*` tables.
- Does not run `scripts/deploy-observability-baseline.sh` or `scripts/deploy-tenant.sh`; upgrades only the `observability-baseline` Helm release.

## What This Retirement Changes

1. **Tenant Loki removed (`loki.enabled: false`)**:
   - Removes Deployment `loki`, Service `loki`, ConfigMap `baseline-loki`, and legacy Grafana dashboard ConfigMap `observability-baseline-dashboard` (frees `100m` CPU request and `256Mi` memory request).
   - Reconfigures `baseline-log-agent` (Alloy) to forward container logs exclusively to `otelcol.receiver.loki.clickhouse.receiver` -> `baseline-log-collector` -> ClickHouse.
   - Skips `scripts/register-observability-loki.py` unless `ENABLE_LEGACY_LOKI=true`.
2. **Legacy alert routes retired (tenant-scoped)**:
   - `infrastructure/helm/tenant-values/clickhouse/document-service.yaml` explicitly sets `monitoring.rules.enabled: false` and `monitoring.dashboard.enabled: false` so `document-service` never renders a `PrometheusRule` with `page: devin` (which would otherwise match shared Alertmanager's `devin-oncall` fallback route).
   - `observability-oncall` (#3736) remains the sole On-Call paging path for `otterworks-clickhouse`.

## Apply (Once Past the Rollback Window)

```sh
# 1. Retire tenant Loki and switch Alloy to ClickHouse-only forwarding
helm upgrade observability-baseline infrastructure/helm/observability-baseline \
  -n otterworks-clickhouse --wait --timeout 8m

# 2. Confirm no tenant PrometheusRule exists and Loki is gone
kubectl -n otterworks-clickhouse get deploy,svc,cm | grep -E 'loki|baseline-log-agent|clickstack|observability-oncall'
kubectl -n otterworks-clickhouse get prometheusrule
```

## Optional Post-Rollback Cleanup

After confirming ClickHouse logs and `observability-oncall` paging are steady:

- Remove the tenant `jaeger` dual-write deployment (`kubectl -n otterworks-clickhouse delete deploy/jaeger svc/jaeger --ignore-not-found`) and drop `traces/jaeger` from `baseline-log-collector` to reclaim an additional `30m` CPU.
- Remove `/var/lib/otterworks/observability-baseline/loki` on the k3s node once historical Loki chunks are no longer needed.

## Emergency Rollback

Re-enable tenant Loki and Alloy dual-write without touching ClickHouse or `monitoring`:

```sh
helm upgrade observability-baseline infrastructure/helm/observability-baseline \
  -n otterworks-clickhouse --set loki.enabled=true --wait --timeout 8m
```
