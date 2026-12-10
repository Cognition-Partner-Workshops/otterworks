-- 001_retention_ttls.sql
-- Sets explicit retention TTLs on all ClickStack 2.48 telemetry tables in `default`.
--
-- Legacy retention baseline (verified read-only on cluster + git):
--   - Tenant Loki (otterworks-clickhouse/loki):       240h (10 days), reject_old_samples_max_age 216h
--   - Shared Prometheus (monitoring/prometheus):      72h  (3 days), no retentionSize cap
--   - Shared Jaeger (monitoring/jaeger):              in-memory ring buffer (MEMORY_MAX_TRACES=20000, volatile)
--
-- Target retention:
--   - 14 days (336h) across logs, traces, metrics, rollups, and sessions:
--       * >= every legacy store (4-day parity/soak buffer above Loki's 240h)
--       * uniform cross-signal window for trace <-> log <-> metric correlation
--       * keeps projected 13-service dual-write footprint (~17.5 GiB realistic / ~60 GiB stress)
--         within the 68 GiB free disk headroom on /var/lib/otterworks (vs 30d default).
-- All tables already carry `ttl_only_drop_parts = 1` from ClickStack 2.48.

ALTER TABLE default.otel_logs
    MODIFY TTL toDateTime(Timestamp) + toIntervalDay(14);

ALTER TABLE default.otel_logs_kv_rollup_15m
    MODIFY TTL Timestamp + toIntervalDay(14);

ALTER TABLE default.otel_traces
    MODIFY TTL toDate(Timestamp) + toIntervalDay(14);

ALTER TABLE default.otel_traces_kv_rollup_15m
    MODIFY TTL Timestamp + toIntervalDay(14);

ALTER TABLE default.hyperdx_sessions
    MODIFY TTL TimestampTime + toIntervalDay(14);

ALTER TABLE default.otel_metrics_gauge
    MODIFY TTL toDateTime(TimeUnix) + toIntervalDay(14);

ALTER TABLE default.otel_metrics_sum
    MODIFY TTL toDateTime(TimeUnix) + toIntervalDay(14);

ALTER TABLE default.otel_metrics_histogram
    MODIFY TTL toDateTime(TimeUnix) + toIntervalDay(14);

ALTER TABLE default.otel_metrics_exponential_histogram
    MODIFY TTL toDateTime(TimeUnix) + toIntervalDay(14);

ALTER TABLE default.otel_metrics_summary
    MODIFY TTL toDateTime(TimeUnix) + toIntervalDay(14);
