# ClickHouse Schemas, Retention, and Versioned DDL (`otterworks-clickhouse`)

Schema verification, retention policy, and versioned DDL for the ClickStack 2.48 (`clickhouse/clickstack-all-in-one:2.48.0`, ClickHouse `26.10.3.7`) deployment in namespace `otterworks-clickhouse`.

## 1. ClickStack 2.48 Tables and Signal Coverage

Verified against both the live `otterworks-clickhouse/clickstack` pod (read-only) and a fresh local `clickhouse/clickstack-all-in-one:2.48.0` container. Every OTel signal type required by the parity manifest has a native ClickStack table in database `default`:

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

## 3. Retention Policy (Legacy vs ClickHouse TTLs)

| Store / Signal | Legacy Retention (Verified) | ClickStack 2.48 Default | Configured TTL (`001_retention_ttls.sql` + `config.d`) | Rationale |
|---|---|---|---|---|
| **Logs** (`otel_logs`, `otel_logs_kv_rollup_15m`) | Tenant Loki `240h` (10d; `reject_old_samples_max_age: 216h`) | `30 DAY` | **`14 DAY` (`336h`)** | Exceeds Loki's 240h by 4 days for parity/soak while staying inside 68 GiB node disk headroom |
| **Traces** (`otel_traces`, `otel_traces_kv_rollup_15m`, `hyperdx_sessions`) | Shared Jaeger in-memory `MEMORY_MAX_TRACES=20000` (volatile on restart) | `30 DAY` | **`14 DAY` (`336h`)** | Far exceeds Jaeger's in-memory buffer; aligns with logs for 14-day trace-to-log correlation |
| **Metrics** (`otel_metrics_{gauge,sum,histogram,exponential_histogram,summary}`) | Shared Prometheus `3d` (`72h`, no `retentionSize` cap) | `30 DAY` | **`14 DAY` (`336h`)** | Exceeds Prometheus's 3d by 11 days; aligns with logs/traces while capping footprint (~17.5 GiB realistic / ~60 GiB stress upper bound at 14d vs ~129 GiB stress at 30d) |
| **ClickHouse `system.*_log`** (`asynchronous_metric_log`, `part_log`, `query_log`, `query_views_log`, `trace_log`) | N/A | No TTL by default (`metric_log` and `processors_profile_log` already carry server-managed 30d TTLs) | **`7 DAY`** | Prevents unbounded internal log growth on `/var/lib/otterworks` |

All telemetry tables keep ClickStack's `ttl_only_drop_parts = 1` setting so daily partitions drop cleanly without expensive row-level delete mutations.

## 4. Versioned DDL Files and Chart Application

- `001_retention_ttls.sql`: sets `14 DAY` TTLs across all 10 `default.*` tables.
- `002_parity_indexes.sql`: adds only the missing skipping indexes (`idx_span_id` on `otel_logs` and `otel_traces`, `idx_status_code` on `otel_traces`, `idx_metric_name` on `otel_metrics_{gauge,sum,histogram}`).
- `003_parity_views.sql`: creates zero-storage compatibility views (`default.otterworks_logs_v`, `default.otterworks_traces_v`, `default.otterworks_metrics_v`).
- `apply-ddl.sh`: idempotent runner invoked by the `clickstack` container's Kubernetes `lifecycle.postStart` hook in `infrastructure/helm/observability-baseline/templates/clickhouse-schema.yaml`. It waits for ClickStack's internal OTel collector to create the base tables, tracks applied `(version, sha256)` pairs in `default.otterworks_schema_migrations`, applies any new/changed SQL files, and sets `7 DAY` TTLs on existing `system.*_log` tables (complementing `/etc/clickhouse-server/config.d/otterworks-system-log-ttl.xml`).

The Helm chart embeds an identical copy under `infrastructure/helm/observability-baseline/files/clickhouse/`, enforced byte-for-byte by `tests/api/test_observability_clickhouse_ddl.py`. A `checksum/clickhouse-ddl` annotation on the `clickstack` Deployment rolls the pod whenever DDL changes.
