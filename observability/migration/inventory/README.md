# Observability migration inventory

## alerts.yaml

Every alerting and recording rule that can evaluate signals of the delivery-catalog
services (`platform/delivery/services.json`, all 13) in `otterworks-clickhouse`, plus
every rule in git and in the shared cluster that does not, each marked with
`tenant.scope`:

| scope | meaning |
| --- | --- |
| `selects-tenant` | evaluates series from `otterworks-clickhouse` today |
| `selects-tenant-when-emitted` | selectors admit the tenant; no tenant series yet (service not deployed, metric not emitted) |
| `other-tenants-only` | pinned to other namespaces, or a source enabled only for other tenants |
| `not-tenant-signal` | cluster, node, control-plane or monitoring-stack metrics only |
| `compose-only` | evaluated only by the local docker-compose stack; `if_loaded_in_cluster` gives the scope it would have |

Each entry has `id`, `source`, `expr`, `for`, `severity`, `labels`, `annotations`,
`links`, `metrics_read`, `services` and `routing` (the receiver each alert reaches in the
Alertmanager or Grafana policy that evaluates it). `services` lists every catalog
service with `deployed_in_tenant` and the rule ids that read it.

Namespaces of customer tenants other than the ones named in `build_alerts.py` are
written as `otterworks-<other-tenant>`; receiver URLs and secrets are never copied.

### Regenerating

`build_alerts.py` reads the git sources from this checkout and a directory of read-only
dumps of the shared cluster (never committed). Every call below is a GET or a `kubectl get`;
nothing writes to `monitoring` or the tenant.

| file | command on the k3s node |
| --- | --- |
| `promrules.yaml` | `kubectl get prometheusrules -A -o yaml` |
| `prom-rules-api.json` | `kubectl get --raw /api/v1/namespaces/monitoring/services/prometheus-prometheus:9090/proxy/api/v1/rules` |
| `am-status.json` | same proxy to `prometheus-alertmanager:9093` `/api/v2/status` |
| `tenant-metrics.json` | Prometheus query `count by (__name__, job) ({namespace="otterworks-clickhouse"})` |
| `ow-metrics.json` | Prometheus query `count by (__name__, job, namespace) ({namespace=~"otterworks-.+"})` |
| `ns-metrics.json` | Prometheus query `count by (__name__) ({namespace=~".+"})` |
| `ch-pods.txt` | `kubectl -n otterworks-clickhouse get deploy -o wide` |
| `monitors.txt` | `kubectl get servicemonitors -A` |

Also checked and recorded under `routing`/`sources` without a dump file: shared Grafana
`/api/v1/provisioning/{alert-rules,contact-points,policies}` and
`/api/prometheus/grafana/api/v1/rules` (no rules, no contact points), and the tenant
Loki ruler `/prometheus/api/v1/rules` (no groups).

```sh
pip install pyyaml promql-parser==0.12.0
python3 observability/migration/inventory/build_alerts.py --live <dump-dir>
python3 -m pytest tests/api/test_alerts_inventory.py   # OTTERWORKS_LIVE_DUMP=<dump-dir> adds the live check
```

## parity-manifest.yaml

`../parity-manifest.yaml` merges the four inventories into one row per alert, recording
rule, dashboard panel, saved log query and trace view (owner, legacy query, empty phase-4
target, parity method, status). Phase 5 proves it; rows with `parity.required: true` must
all reach `proven`. Regenerate after any inventory change:

```sh
python3 observability/migration/build_parity_manifest.py          # --check fails if stale
python3 -m pytest tests/api/test_parity_manifest.py
```
