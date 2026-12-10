-- 002_parity_indexes.sql
-- Adds only the missing secondary skipping indexes required for parity queries
-- and cross-signal correlation. ClickStack 2.48 already indexes TraceId,
-- ResourceAttributes, ScopeAttributes, LogAttributes/SpanAttributes, Body,
-- SpanName, Duration, and TimeUnix.

-- Span-level correlation on logs (TraceId is already indexed by idx_trace_id).
ALTER TABLE default.otel_logs
    ADD INDEX IF NOT EXISTS idx_span_id SpanId TYPE bloom_filter(0.001) GRANULARITY 1;

-- Span-level lookup and error-status filtering on traces.
ALTER TABLE default.otel_traces
    ADD INDEX IF NOT EXISTS idx_span_id SpanId TYPE bloom_filter(0.001) GRANULARITY 1,
    ADD INDEX IF NOT EXISTS idx_status_code StatusCode TYPE set(8) GRANULARITY 1;

-- Cross-service MetricName filtering (ServiceName leads ORDER BY on metric tables;
-- cluster/namespace alert & dashboard queries often filter by MetricName alone).
ALTER TABLE default.otel_metrics_gauge
    ADD INDEX IF NOT EXISTS idx_metric_name MetricName TYPE set(500) GRANULARITY 1;

ALTER TABLE default.otel_metrics_sum
    ADD INDEX IF NOT EXISTS idx_metric_name MetricName TYPE set(500) GRANULARITY 1;

ALTER TABLE default.otel_metrics_histogram
    ADD INDEX IF NOT EXISTS idx_metric_name MetricName TYPE set(500) GRANULARITY 1;
