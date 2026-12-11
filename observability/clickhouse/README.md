# ClickHouse Schemas, Retention, and Versioned DDL (`otterworks-clickhouse`)

Schema verification, live TTL audit, compliance retention policy, storage headroom, and versioned DDL for the ClickStack 2.48 (`clickhouse/clickstack-all-in-one:2.48.0`, ClickHouse `26.10.3.7`) deployment in namespace `otterworks-clickhouse`.

## Compliance retention policy

| Tenant telemetry | Retention |
|---|---:|
| `audit-service` logs, including debug | 400 days |
| Debug logs from all other services | 3 days |
| All other telemetry, including traces, metrics, rollups and RUM sessions | 30 days |

Apply this policy in the numbered migration that adds each new telemetry table. For tables that store raw logs, use one row-expiration rule with audit-service first, OTLP DEBUG severity numbers 5–8 (or case-insensitive `debug` severity text) second, and 30 days otherwise. Mixed-retention parts must permit row-level expiry (`ttl_only_drop_parts = 0`); do not add a separate unconditional 30-day TTL.

The chart applies migration `004` on rollout. ClickHouse expires rows during TTL merges rather than at the instant they cross the threshold. The change cannot recover logs already removed under the former 30-day TTL. The audit and headroom figures below describe the prior, uniform 30-day baseline, not the storage impact of keeping audit-service logs for 400 days.

## 1. ClickStack 2.48 Tables and Signal Coverage

Verified read-only against the live `otterworks-clickhouse/clickstack` pod (snapshot `2026-12-10T20:38Z`) and a fresh local `clickhouse/clickstack-all-in-one:2.48.0` container. Every OTel signal type required by the parity manifest has a native ClickStack table in database `default`:

| Signal | ClickStack 2.48 Table | Engine | Partition Key | Sorting Key | Built-in Indexes |
|---|---|---|---|---|---|
| Logs | `default.otel_logs` | `MergeTree` | `toDate(Timestamp)` | `toStartOfFiveMinutes(Timestamp), ServiceName, Timestamp` | `idx_trace_id`, `idx_session_id`, `idx_res_attr_{key,items}`, `idx_scope_attr_{key,items}`, `idx_log_attr_{key,items}`, `idx_lower_body` |
| Log rollup (15m) | `default.otel_logs_kv_rollup_15m` (+ `_mv`) | `SummingMergeTree` | `toDate(Timestamp)` | `ColumnIdentifier, Key, Timestamp, Value` | `idx_count_minmax`, `idx_timestamp_minmax` |
| Traces | `default.otel_traces` | `MergeTree` | `toDate(Timestamp)` | `ServiceName, SpanName, toDateTime(Timestamp)` | `idx_trace_id`, `idx_rum_session_id`, `idx_res_attr_{key,items}`, `idx_span_attr_{key,items}`, `idx_duration`, `idx_lower_span_name` |
| Trace rollup (15m) | `default.otel_traces_kv_rollup_15m` (+ `_mv`) | `SummingMergeTree` | `toDate(Timestamp)` | `ColumnIdentifier, Key, Timestamp, Value` | `idx_count_minmax`, `idx_timestamp_minmax` |
| Metrics (gauge) | `default.otel_metrics_gauge` | `MergeTree` | `toDate(TimeUnix)` | `ServiceName, MetricName, toStartOfHour(TimeUnix), cityHash64(Attributes), TimeUnix` | `idx_res_attr_{key,value}`, `idx_scope_attr_{key,value}`, `idx_attr_{key,value}`, `idx_time_minmax` |
| Metrics (sum / counter) | `default.otel_metrics_sum` | `MergeTree` | `toDate(TimeUnix)` | `ServiceName, MetricName, toStartOfHour(TimeUnix), cityHash64(Attributes), TimeUnix` | Same as gauge |
| Metrics (histogram) | `default.otel_metrics_histogram` | `MergeTree` | `toDate(TimeUnix)` | `ServiceName, MetricName, toStartOfHour(TimeUnix), cityHash64(Attributes), TimeUnix` | Same as gauge |
| Metrics (exp. histogram) | `default.otel_metrics_exponential_histogram` | `MergeTree` | `toDate(TimeUnix)` | `ServiceName, MetricName, toStartOfHour(TimeUnix), cityHash64(Attributes), TimeUnix` | Same as gauge |
| Metrics (summary) | `default.otel_metrics_summary` | `MergeTree` | `toDate(TimeUnix)` | `ServiceName, MetricName, toStartOfHour(TimeUnix), cityHash64(Attributes), TimeUnix` | Same as gauge |
| RUM sessions | `default.hyperdx_sessions` | `MergeTree` | `toDate(TimestampTime)` | `ServiceName, TimestampTime, Timestamp` | `idx_trace_id`, `idx_session_id`, `idx_rum_session_id`, attr bloom filters, `idx_lower_body` |

## 2. Parity Attribute and Loki-Label Mapping

| Parity Requirement / Legacy Label | Logs (`otel_logs`) | Traces (`otel_traces`) | Metrics (`otel_metrics_*`) | Parity View Column |
|---|---|---|---|---|
| `service` / Loki `service_name` | `ServiceName` | `ServiceName` | `ServiceName` | `service_name` |
| `namespace` / Loki `k8s_namespace_name` | `ResourceAttributes['k8s.namespace.name']` (materialized as `__hdx_materialized_k8s.namespace.name`) | `ResourceAttributes['k8s.namespace.name']` | `ResourceAttributes['k8s.namespace.name']` | `k8s_namespace_name` |
| Loki `k8s_pod_name` | `ResourceAttributes['k8s.pod.name']` (materialized) | `ResourceAttributes['k8s.pod.name']` | `ResourceAttributes['k8s.pod.name']` | `k8s_pod_name` |
| Loki `k8s_container_name` | `ResourceAttributes['k8s.container.name']` (materialized) | `ResourceAttributes['k8s.container.name']` | `ResourceAttributes['k8s.container.name']` | `k8s_container_name` |
| Loki `instance` | Derived `<ns>/<pod>:<container>` | — | — | `instance` (`otterworks_logs_v`) |
| Loki `job` | `ResourceAttributes['service.job']` / `LogAttributes['job']` / `'otel'` | — | — | `job` (`otterworks_logs_v`) |
| Loki `dataset` (`synthetic`) | `ResourceAttributes['dataset']` / `LogAttributes['dataset']` | `ResourceAttributes['dataset']` / `SpanAttributes['dataset']` | `ResourceAttributes['dataset']` / `Attributes['dataset']` | `dataset` |
| Loki `detected_level` | `lower(SeverityText)` (`'unknown'` if empty) | — | — | `detected_level` (`otterworks_logs_v`) |
| `trace_id` | `TraceId` | `TraceId` | `Exemplars.TraceId` | `trace_id` / `exemplar_trace_ids` |
| `span_id` | `SpanId` | `SpanId` | `Exemplars.SpanId` | `span_id` / `exemplar_span_ids` |
| Fixture / tenant correlation (`tenant_id`, `document_id`) | `LogAttributes['tenant_id']`, `LogAttributes['document_id']` | `SpanAttributes['tenant_id']`, `SpanAttributes['document_id']` | `Attributes['tenant_id']`, `Attributes['document_id']` | `tenant_id`, `document_id` (logs/traces); `attributes` (metrics) |

## 3. Historical Live TTL Audit (Before Compliance Retention)

The original parity migration kept the tenant's existing **30-day** ClickHouse retention without shortening any live TTL. Migration `004` supersedes that decision for raw logs only.

### Legacy Store Retention (Verified Read-Only)

| Legacy Store | Verified Retention |
|---|---|
| Tenant Loki (`otterworks-clickhouse/loki`) | `240h` (10 days), `reject_old_samples_max_age: 216h` (9 days), `retention_delete_delay: 2h` |
| Shared Prometheus (`monitoring/prometheus-prometheus`) | `3d` (`72h`), no `retentionSize` cap |
| Shared Jaeger (`monitoring/jaeger`) | In-memory ring buffer (`jaegertracing/all-in-one:1.62.0`, `MEMORY_MAX_TRACES=20000`, volatile across restarts) |

### Live ClickHouse `default.*` Tables (`otterworks-clickhouse/clickstack`, Read-Only)

| Table | Engine | Live Rows | On-Disk Size | Live TTL Clause | Policy / Action |
|---|---|---:|---:|---|---|
| `default.hyperdx_sessions` | `MergeTree` | 0 | 0.00 B | `TTL TimestampTime + toIntervalDay(30)` | **Untouched** (`>= 30d`) |
| `default.otel_logs` | `MergeTree` | 16,800 | 4.11 MiB | `TTL toDateTime(Timestamp) + toIntervalDay(30)` | **Untouched** (`>= 30d`) |
| `default.otel_logs_attr_kv_rollup_15m_mv` | `MaterializedView` | — | — | N/A (view) | N/A |
| `default.otel_logs_kv_rollup_15m` | `SummingMergeTree` | 9,408 | 35.08 KiB | `TTL Timestamp + toIntervalDay(30)` | **Untouched** (`>= 30d`) |
| `default.otel_metrics_exponential_histogram` | `MergeTree` | 0 | 0.00 B | `TTL toDateTime(TimeUnix) + toIntervalDay(30)` | **Untouched** (`>= 30d`) |
| `default.otel_metrics_gauge` | `MergeTree` | 19,893 | 745.25 KiB | `TTL toDateTime(TimeUnix) + toIntervalDay(30)` | **Untouched** (`>= 30d`) |
| `default.otel_metrics_histogram` | `MergeTree` | 123 | 29.10 KiB | `TTL toDateTime(TimeUnix) + toIntervalDay(30)` | **Untouched** (`>= 30d`) |
| `default.otel_metrics_sum` | `MergeTree` | 3,891 | 47.98 KiB | `TTL toDateTime(TimeUnix) + toIntervalDay(30)` | **Untouched** (`>= 30d`) |
| `default.otel_metrics_summary` | `MergeTree` | 0 | 0.00 B | `TTL toDateTime(TimeUnix) + toIntervalDay(30)` | **Untouched** (`>= 30d`) |
| `default.otel_traces` | `MergeTree` | 16,800 | 2.55 MiB | `TTL toDate(Timestamp) + toIntervalDay(30)` | **Untouched** (`>= 30d`) |
| `default.otel_traces_kv_rollup_15m` | `SummingMergeTree` | 4,032 | 32.28 KiB | `TTL Timestamp + toIntervalDay(30)` | **Untouched** (`>= 30d`) |
| `default.otel_traces_kv_rollup_15m_mv` | `MaterializedView` | — | — | N/A (view) | N/A |

All 10 live `default.*` MergeTree/SummingMergeTree tables already carry `toIntervalDay(30)` (`720h`, exceeding every legacy store) and `ttl_only_drop_parts = 1`. None is below 30 days.

### Live ClickHouse `system.*_log` Tables (`otterworks-clickhouse/clickstack`, Read-Only)

| Table | Engine | Live Rows | On-Disk Size | Live TTL Clause | Policy / Action |
|---|---|---:|---:|---|---|
| `system.asynchronous_metric_log` | `MergeTree` | 1,143,083 | 947.10 KiB | *None (unbounded)* | Set to **`30 DAY`** (`config.d` XML + guarded `apply-ddl.sh`) |
| `system.metric_log` | `MergeTree` | 3,779 | 1.06 MiB | *None (unbounded)* | **Left unbounded** (>600 KB metadata exceeds default 262 KB `max_query_size` on `ALTER`) |
| `system.part_log` | `MergeTree` | 8,989 | 772.76 KiB | *None (unbounded)* | Set to **`30 DAY`** (`config.d` XML + guarded `apply-ddl.sh`) |
| `system.processors_profile_log` | `MergeTree` | 7,301 | 204.91 KiB | `TTL event_date + toIntervalDay(30)` | **Untouched** (`>= 30d`) |
| `system.query_log` | `MergeTree` | 2,594 | 456.21 KiB | *None (unbounded)* | Set to **`30 DAY`** (`config.d` XML + guarded `apply-ddl.sh`) |
| `system.query_views_log` | `MergeTree` | 162 | 23.65 KiB | *None (unbounded)* | Set to **`30 DAY`** (`config.d` XML + guarded `apply-ddl.sh`) |
| `system.trace_log` | `MergeTree` | 87,288 | 2.30 MiB | *None (unbounded)* | Set to **`30 DAY`** (`config.d` XML + guarded `apply-ddl.sh`) |
| `system.user_query_log` | `SystemUserQueryLog` | — | — | N/A (non-MergeTree) | N/A |

## 4. Storage Headroom at 30-Day Retention (vs 68 GiB Free)

Live node `/var/lib/otterworks` (`vol-06b95e4098bb192e3`, 100 GiB gp3) has **68 GiB free** (98 GiB total, 26 GiB used). Using the per-row disk rates measured in PR #3705 (`~256 B/log`, `~159 B/span`, `~40 B/gauge`, `~22 B/sum`, `~343 B/histogram`):

| Workload Profile (All 13 Catalog Services) | Daily Telemetry Rate | 30-Day Telemetry | Overhead (`system.*_log` 30d + Mongo + Loki 10d) | Projected 30-Day Total | Fits in 68 GiB Free? |
|---|---:|---:|---:|---:|---|
| **Batched demo load** (~10 logs/s, ~5 spans/s, ~173 metric pts/s) | ~1.09 GiB/day (logs 0.25 + traces 0.09 + metrics 0.75) | ~32.7 GiB | ~3–5 GiB | **~36–38 GiB** | **Yes** (~30–32 GiB margin, ~1.8x headroom) |
| **Continuous 13-service upper bound** (100 logs/s, 50 spans/s, 173 metric pts/s) | ~4.10 GiB/day | ~123 GiB | ~3–6 GiB | **~126–129 GiB** | **NO — exceeds 68 GiB free by ~58–61 GiB** |

**Headroom flag:** at 30-day retention, the **continuous 13-service stress upper bound (~126–129 GiB) does not fit** on the current 100 GiB EBS volume (68 GiB free). Batched demo load (~36–38 GiB) fits with ~30 GiB to spare, and the tenant's 1-CPU `ResourceQuota` already prevents running all 13 services continuously at peak rate. Before running sustained full-catalog stress at 30-day retention, expand `vol-06b95e4098bb192e3` to `>= 200 GiB` (or monitor `/var/lib/otterworks` usage above 75%).

## 5. Versioned DDL Files and Chart Application

- `001_retention_ttls.sql`: documents the 30-day non-shortening policy; leaves all 10 live `default.*` tables untouched (all already have `toIntervalDay(30)`).
- `002_parity_indexes.sql`: adds only the missing skipping indexes (`idx_span_id` on `otel_logs` and `otel_traces`, `idx_status_code` on `otel_traces`, `idx_metric_name` on `otel_metrics_{gauge,sum,histogram}`).
- `003_parity_views.sql`: creates zero-storage compatibility views (`default.otterworks_logs_v`, `default.otterworks_traces_v`, `default.otterworks_metrics_v`).
- `004_compliance_log_retention.sql`: replaces the raw log TTL with the tiered compliance policy above. Other telemetry tables already have 30-day TTLs.
- `006_counter_metric_projection.sql`: adds a metric-first, 512-row projection to `otel_metrics_sum` for ClickStack's short counter windows. Existing parts are materialized asynchronously; new parts write the projection with a subset of the base columns. The query, base sort key, and TTL are unchanged.
- `apply-ddl.sh`: idempotent runner invoked by the `clickstack` container's Kubernetes `lifecycle.postStart` hook in `infrastructure/helm/observability-baseline/templates/stack.yaml`. It waits for ClickStack's internal OTel collector to create the base tables and tracks applied `(version, sha256)` pairs in `default.otterworks_schema_migrations`. Only `004` may override the non-shortening guard for `default.otel_logs`; other tables keep the 30-day fallback (complementing `/etc/clickhouse-server/config.d/otterworks-system-log-ttl.xml`).

The Helm chart embeds an identical copy under `infrastructure/helm/observability-baseline/files/clickhouse/`, enforced byte-for-byte (along with the compliance exception to the `>= 30d` TTL floor) by `tests/api/test_observability_clickhouse_ddl.py`. A `checksum/clickhouse-ddl` annotation on the `clickstack` Deployment rolls the pod whenever DDL changes.
