# Observability Baseline (`otterworks-clickhouse`)

Helm chart for the `otterworks-clickhouse` observability migration baseline: ClickStack (ClickHouse + HyperDX UI + MongoDB metadata), Loki (legacy log store), Grafana Alloy (`baseline-log-agent`), and the tenant OTel Collector (`baseline-log-collector`).

The chart fails to render in any namespace other than `otterworks-clickhouse`.

## Security and Pinning Verification

- **Immutable image digests:** `values.yaml` pins `clickstackImage`, `lokiImage`, `logAgentImage`, and `collectorImage` by OCI index `@sha256:...` digest so deployments are reproducible across reconciles. `templates/stack.yaml` enforces `repo:tag@sha256:<64-hex>` at render time; run `./verify-image-pins.sh` (supports `crane`, `docker buildx`, `k3s crictl`, or `--format-only`) before deploying to confirm every pin resolves.
- **No `LoadBalancer` Services (AGENTS.md):** Every `Service` (`clickstack`, `loki`, `baseline-log-collector`) explicitly sets `type: ClusterIP`. ClickStack UI (`8080`) is exposed only through `Ingress/clickstack` (`clickstack.demo.otterworks.app`, TLS via `cert-manager`, HTTP basic auth via `obs-basic-auth`). OTLP port `4318` is never exposed on the Ingress.
- **NetworkPolicy (`templates/networkpolicy.yaml`):** `NetworkPolicy/clickstack` selects `app: clickstack` and admits ingress only from:
  - `podSelector: { app: baseline-log-collector }` on TCP `4318` (`otlp-http`)
  - `namespaceSelector: { kubernetes.io/metadata.name: ingress-nginx }` on TCP `8080` (`http`)
  - **Interaction with `tenant-isolation`:** `scripts/deploy-tenant.sh` installs a namespace-wide `NetworkPolicy/tenant-isolation` (`podSelector: {}`) allowing ingress from `otterworks-clickhouse`, `ingress-nginx`, and `monitoring`. Because Kubernetes NetworkPolicies are additive, `tenant-isolation` still permits intra-namespace and `monitoring` pods to reach `clickstack` until `tenant-isolation` excludes `app: clickstack` (e.g. `matchExpressions: [{key: app, operator: NotIn, values: [clickstack]}]`).
- **Secrets management:** `ENABLE_INGESTION_API_KEY=true` is enabled on ClickStack. Both `INGESTION_API_KEY` (ClickStack) and `OTLP_INGEST_TOKEN` (collector) are mounted from Kubernetes Secret `baseline-otlp` (`key`), created out-of-band by `scripts/deploy-observability-baseline.sh`. `obs-basic-auth` is copied out-of-band from `monitoring`. No credentials or tokens are committed in this chart.

## Headroom Analysis

### 1. Node Storage (`hostPath` `/var/lib/otterworks/observability-baseline/`)

Measured on the live k3s node (`i-06c6b7d2930ccc454`, `m6a.2xlarge`, 8 vCPU / 32 GiB RAM, 100 GiB gp3 EBS `vol-06b95e4098bb192e3` mounted at `/var/lib/otterworks`):

| Path / Mount | Size / Used | Free / Notes |
|---|---:|---|
| `/var/lib/otterworks` (`/dev/nvme1n1`) | 98 GiB total, 26 GiB used (28%) | **68 GiB available** |
| `/var/lib/otterworks/k3s` | 25 GiB | Shared cluster containerd images and state |
| `/var/lib/otterworks/postgres` | 306 MiB | Shared PostgreSQL |
| `/var/lib/otterworks/observability-baseline/clickstack` | 188 MiB | ClickHouse `/var/lib/clickhouse` (`default.otel_*` active parts: 7.58 MiB; remainder is `system` tables/metadata) |
| `/var/lib/otterworks/observability-baseline/clickstack-mongo` | 301 MiB | MongoDB `/data/db` (WiredTiger journal pre-allocation ~300 MiB fixed; collections <1 MiB) |
| `/var/lib/otterworks/observability-baseline/loki` | 4.0 MiB | Legacy Loki chunks/index (240h retention) |

Measured ClickHouse active part footprint (`system.parts`, non-system tables):

| Table | Rows | On-Disk | Uncompressed | Bytes/Row (Disk) |
|---|---:|---:|---:|---:|
| `default.otel_logs` | 16,800 | 4.11 MiB | 8.06 MiB | ~256 B |
| `default.otel_traces` | 16,800 | 2.55 MiB | 5.10 MiB | ~159 B |
| `default.otel_metrics_gauge` | 18,911 | 738 KiB | 4.83 MiB | ~40 B |
| `default.otel_metrics_sum` | 2,906 | 62 KiB | 1.37 MiB | ~22 B |
| `default.otel_metrics_histogram` | 83 | 28 KiB | 69 KiB | ~343 B |
| `default.otel_*_kv_rollup_15m` | 13,440 | 67 KiB | 349 KiB | ~5 B |

**Full-catalog dual-write storage projection (all 13 services in `platform/delivery/services.json`, 10-day / 240h retention matching Loki):**

- **Realistic batched demo load** (active batch under 1-CPU quota: ~10 log lines/s, ~5 spans/s, ~173 metric points/s across ~2,600 series at 15s interval):
  - Logs: ~0.25 GiB/day (~2.5 GiB / 10d)
  - Traces: ~0.09 GiB/day (~0.9 GiB / 10d)
  - Metrics: ~0.75 GiB/day (~7.5 GiB / 10d; ~11.2 GiB / 15d)
  - **Total (including ~1.5 GiB ClickHouse `system` logs, Mongo metadata, and Loki): ~12.5 GiB / 10d** — **>5x headroom** within the 68 GiB free.
- **Continuous full-catalog stress upper bound** (all 13 services concurrently at 100 logs/s, 50 spans/s, 173 metric points/s):
  - ~4.1 GiB/day → **~43 GiB / 10d** (fits in 68 GiB free with ~25 GiB margin, leaving tighter room for k3s image growth).
- **Guardrail:** Configure table TTLs (including ClickHouse `system.*_log` tables) in step `s2.2` before sustained dual-write, and alert/prune if `/var/lib/otterworks` exceeds 75% (73.5 GiB used).

### 2. Tenant 1-CPU Quota and Batch Headroom (`ResourceQuota/tenant-quota`)

Live `otterworks-clickhouse` quota snapshot (`kubectl -n otterworks-clickhouse describe resourcequota tenant-quota`):

| Resource | Used | Hard | Remaining |
|---|---:|---:|---:|
| `requests.cpu` | `900m` | `1` (`1000m`) | **`100m`** |
| `requests.memory` | `4032Mi` | `8Gi` (`8192Mi`) | `4160Mi` |
| `limits.cpu` | `8350m` | `12` (`12000m`) | `3650m` |
| `limits.memory` | `10496Mi` | `20Gi` (`20480Mi`) | `9984Mi` |
| `pods` | `11` | `40` | `29` |

#### Fixed Observability + Backing Floor (`650m` CPU req / `2880Mi` mem req)

| Component | CPU Req | Mem Req | CPU Lim | Mem Lim | Live Usage (`kubectl top`) |
|---|---:|---:|---:|---:|---:|
| `clickstack` | `330m` | `2048Mi` | `2000m` | `6144Mi` | `66m` / `758Mi` |
| `loki` | `100m` | `256Mi` | `2000m` | `1024Mi` | `9m` / `112Mi` |
| `baseline-log-agent` (Alloy) | `40m` | `128Mi` | `300m` | `256Mi` | `3m` / `42Mi` |
| `baseline-log-collector` (OTel) | `30m` | `128Mi` | `300m` | `256Mi` | `1m` / `28Mi` |
| **Observability subtotal** | **`500m`** | **`2560Mi`** | **`4600m`** | **`7680Mi`** | **`79m` / `940Mi`** |
| `meilisearch` | `100m` | `256Mi` | `500m` | `512Mi` | `1m` / `7Mi` |
| `redis` | `50m` | `64Mi` | `250m` | `256Mi` | `4m` / `3Mi` |
| **Fixed floor subtotal** | **`650m`** | **`2880Mi`** | **`5350m`** | **`8448Mi`** | **`84m` / `950Mi`** |

#### Full Delivery Catalog (`platform/delivery/services.json`, 13 services)

| Service | Deployed Today | JVM | Chart Default Req | Tenant Override Req |
|---|:---:|:---:|---:|---:|
| `api-gateway` | yes (core) | no | `100m` / `128Mi` | `50m` / `128Mi` |
| `auth-service` | yes (core) | yes | `100m` / `128Mi` | `50m` / `512Mi` |
| `file-service` | yes (core) | no | `100m` / `128Mi` | `50m` / `128Mi` |
| `document-service` | yes (core) | no | `100m` / `128Mi` | `50m` / `256Mi` |
| `web-app` | yes (core) | no | `100m` / `128Mi` | `50m` / `128Mi` |
| `collab-service` | no | no | `100m` / `128Mi` | — |
| `notification-service` | no | yes | `100m` / `128Mi` | — |
| `search-service` | no | no | `100m` / `128Mi` | — |
| `analytics-service` | no | yes | `100m` / `128Mi` | — |
| `admin-service` | no | no | `100m` / `128Mi` | — |
| `audit-service` | no | no | `100m` / `128Mi` | — |
| `report-service` | no | yes | `100m` / `256Mi` | — |
| `admin-dashboard` | no | no | `100m` / `128Mi` | — |

**Room available for non-core service batches under the `1` CPU quota:**

- `requests.cpu` is the binding constraint (`requests.memory` has `4160Mi` free).
- **With all 5 core services running (`250m`):** **`100m` CPU req remains** — fits **1** non-core service at chart default (`100m`), or **2** non-core services if given `50m` overrides in `infrastructure/helm/tenant-values/clickhouse/`.
- **With unused core services scaled to 0 during a non-core wave:** up to **`350m` CPU req** (`5312Mi` mem req) is available above the `650m` fixed floor — fits up to **7** services at `50m` CPU each (e.g., `api-gateway` + `auth-service` + 5 non-core services) or **3** services at default `100m` each. Note that JVM services (`notification-service`, `analytics-service`, `report-service`) should budget `512Mi` memory request (`1Gi` limit) like `auth-service`.

## Backup and Restore (`clickstack` Data + Mongo Metadata)

ClickStack stores state on two node `hostPath` volumes backed by EBS `vol-06b95e4098bb192e3`:

- **ClickHouse data:** `/var/lib/otterworks/observability-baseline/clickstack` (container `/var/lib/clickhouse`)
- **MongoDB metadata (HyperDX dashboards, saved searches, alerts, sources, users):** `/var/lib/otterworks/observability-baseline/clickstack-mongo` (container `/data/db`)

`clickhouse/clickstack-all-in-one:2.48.0` includes `clickhouse-client` and `tar`, but **does not bundle `mongodump`/`mongorestore`**. Because the Deployment runs `replicas: 1` with `strategy.type: Recreate`, a brief quiesced `hostPath` archive is the cleanest way to capture both stores consistently at the same point in time.

### Procedure A: Quiesced `hostPath` Backup (Recommended)

Run on the k3s node (via `scripts/node.sh session`):

```bash
set -euo pipefail
TS="$(date -u +%Y%m%dT%H%M%SZ)"
BACKUP_DIR="/var/lib/otterworks/backups/clickstack-${TS}"
install -d -m 0700 "$BACKUP_DIR"

# 1. Scale ClickStack to 0 so ClickHouse and MongoDB WiredTiger flush and release locks cleanly.
k3s kubectl -n otterworks-clickhouse scale deploy/clickstack --replicas=0
k3s kubectl -n otterworks-clickhouse wait --for=delete pod -l app=clickstack --timeout=120s

# 2. Archive both volumes preserving numeric ownership and permissions.
tar --numeric-owner -czf "${BACKUP_DIR}/clickhouse-data.tar.gz" \
  -C /var/lib/otterworks/observability-baseline clickstack
tar --numeric-owner -czf "${BACKUP_DIR}/clickstack-mongo.tar.gz" \
  -C /var/lib/otterworks/observability-baseline clickstack-mongo
(cd "$BACKUP_DIR" && sha256sum clickhouse-data.tar.gz clickstack-mongo.tar.gz > SHA256SUMS)

# 3. Bring ClickStack back up and wait for readiness.
k3s kubectl -n otterworks-clickhouse scale deploy/clickstack --replicas=1
k3s kubectl -n otterworks-clickhouse rollout status deploy/clickstack --timeout=300s
```

Optionally copy `"$BACKUP_DIR"` to off-node storage (e.g. an encrypted S3 backup prefix) and remove local archives once off-node copy is verified so `/var/lib/otterworks` headroom is preserved.

### Procedure A: Restore

```bash
set -euo pipefail
BACKUP_DIR="/var/lib/otterworks/backups/clickstack-<TIMESTAMP>"
BASE="/var/lib/otterworks/observability-baseline"
TS="$(date -u +%Y%m%dT%H%M%SZ)"

# 1. Verify archive checksums before touching live data.
(cd "$BACKUP_DIR" && sha256sum -c SHA256SUMS)

# 2. Stop ClickStack.
k3s kubectl -n otterworks-clickhouse scale deploy/clickstack --replicas=0
k3s kubectl -n otterworks-clickhouse wait --for=delete pod -l app=clickstack --timeout=120s

# 3. Move current directories aside (rollback safety), then extract.
mv "${BASE}/clickstack" "${BASE}/clickstack.pre-restore-${TS}"
mv "${BASE}/clickstack-mongo" "${BASE}/clickstack-mongo.pre-restore-${TS}"
tar --numeric-owner -xzf "${BACKUP_DIR}/clickhouse-data.tar.gz" -C "$BASE"
tar --numeric-owner -xzf "${BACKUP_DIR}/clickstack-mongo.tar.gz" -C "$BASE"

# 4. Restart ClickStack and verify both ClickHouse data and HyperDX metadata.
k3s kubectl -n otterworks-clickhouse scale deploy/clickstack --replicas=1
k3s kubectl -n otterworks-clickhouse rollout status deploy/clickstack --timeout=300s
k3s kubectl -n otterworks-clickhouse exec deploy/clickstack -- \
  clickhouse-client --query "SELECT database, table, sum(rows) FROM system.parts WHERE active AND database = 'default' GROUP BY database, table ORDER BY table"
```

Once verified (including HyperDX dashboards/alerts at `https://clickstack.demo.otterworks.app`), delete `${BASE}/clickstack*.pre-restore-${TS}` to reclaim disk space.

### Procedure B: Node-Level EBS Snapshot (DR)

For full-volume disaster recovery of `/var/lib/otterworks` (`vol-06b95e4098bb192e3`):

```bash
# Optionally quiesce deploy/clickstack first for clean WiredTiger/ClickHouse state.
aws ec2 create-snapshot \
  --region "${AWS_REGION:-us-east-1}" \
  --volume-id vol-06b95e4098bb192e3 \
  --description "otterworks-clickhouse clickstack backup $(date -u +%Y%m%dT%H%M%SZ)"
```

Without quiescing, an EBS snapshot is crash-consistent (ClickHouse and WiredTiger replay journals on boot); quiescing `deploy/clickstack` first guarantees clean state.

## Dual-Write Collector Hardening (`baseline-log-collector`)

`baseline-log-collector` (`templates/collector-config.yaml`, `templates/stack.yaml`) is hardened as the tenant dual-write hub while keeping the OTLP/HTTP endpoint at `baseline-log-collector:4318` and CPU request at `30m` (preserving the `500m` observability subtotal and `100m` batch headroom):

- **Persistent sending queue & retry per exporter:** `otlphttp/clickstack` writes its persistent queue via `file_storage/clickstack` under `/var/lib/otelcol/queue/clickstack`, backed by a tenant-scoped node `hostPath` at `/var/lib/otterworks/observability-baseline/collector-queue` (`type: DirectoryOrCreate`, no PVC/PV/StorageClass since the hosted cluster has no StorageClass). Target directory size bound is **<= 1 GiB** (~3% of the ~31 GiB remaining disk headroom after ~37 GiB 30-day batched ClickHouse retention of 68 GiB free), enforced via `queue_size: 2048` + `send_batch_max_size: 1024` and bbolt compaction (`on_start`, `on_rebound` at 64 MiB/16 MiB). `retry_on_failure` uses bounded exponential backoff (`5s` → `30s`, `max_elapsed_time: 300s`).
- **Back-pressure isolation for phase 3 legacy exporters:** `otlphttp/clickstack` uses `block_on_overflow: false` and dedicated pipelines (`logs/clickstack`, `metrics/clickstack`, `traces/clickstack`). Enabling `collector.legacyExporter` in `values.yaml` adds a separate `file_storage/legacy` directory (`/var/lib/otelcol/queue/legacy`), separate `sending_queue` (`block_on_overflow: false`), and separate `*/legacy` pipelines so a ClickStack outage never back-pressures legacy delivery.
- **Core-service memory & batch sizing:** `memory_limiter` (`limit_mib: 180`, `spike_limit_mib: 45`, `check_interval: 1s`) fits inside the `256Mi` container memory limit; `batch` (`timeout: 5s`, `send_batch_size: 512`, `send_batch_max_size: 1024`) bounds burst memory for the five core services.
- **Collector self-metrics to ClickStack:** `service.telemetry.metrics` (`level: detailed`) exports `otelcol_receiver_accepted_*`, `otelcol_receiver_refused_*`, `otelcol_processor_dropped_*`, `otelcol_exporter_sent_*`, `otelcol_exporter_send_failed_*`, `otelcol_exporter_enqueue_failed_*`, and `otelcol_exporter_queue_*` (per exporter) to ClickStack via OTLP/HTTP every 30s (`Authorization: ${env:OTLP_INGEST_TOKEN}`), plus a local Prometheus pull endpoint on `:8888`.
- **Non-root & namespace-scoped (within 30m CPU budget):** Because Kubernetes `fsGroup` does not apply to `hostPath`, a minimal `init-queue-dir` initContainer (reusing the pinned `clickstackImage`, `readOnlyRootFilesystem: true`, `allowPrivilegeEscalation: false`, `capabilities: { drop: [ALL], add: [CHOWN, FOWNER, DAC_OVERRIDE] }`) creates `clickstack/` and `legacy/` and runs `chown -R 10001:10001` only on `/var/lib/otelcol/queue`. Its resources (`10m`/`32Mi` req, `100m`/`128Mi` lim) stay below the collector container's own `30m`/`128Mi` req (`300m`/`256Mi` lim), so the Pod's effective quota footprint (`max(app, init)`) remains `30m`/`128Mi` with zero growth in the `500m` observability subtotal. The `collector` container itself runs strictly non-root (`10001:10001`), `readOnlyRootFilesystem: true`, `allowPrivilegeEscalation: false`, `capabilities.drop: [ALL]`, `seccompProfile: RuntimeDefault`, `automountServiceAccountToken: false`, with `health_check` readiness/liveness probes on `:13133`.
- **Local offline mirror:** `observability/otel/baseline-collector-config.yaml` and `docker-compose.observability-migration.yml` mirror the chart config and pinned digests for offline validation and outage testing.

### ClickStack export alerts

The shared Prometheus Operator (`monitoring.coreos.com/v1`, release
`prometheus`) scrapes the collector and Alloy every 15 seconds. Alloy counts the
collector's ClickStack retry log messages without forwarding them to Loki or
ClickStack. The collector's own metrics report per-signal queue utilization
(at least 70% for 30 seconds), rejected enqueues and terminal send failures.
The failure relabel keeps the signal and failure type distinct even when
different counters have the same original labels. The rules evaluate in shared
Prometheus and use the existing `page: devin` Alertmanager route. No ClickStack
or Loki component is needed for evaluation or routing.

Run the rule tests from this chart directory:

```sh
promtool test rules tests/collector-export-alerts.test.yaml
```
