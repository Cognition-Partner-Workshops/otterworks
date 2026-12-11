-- Cross-service metric windows filter by metric name and time, not service.
ALTER TABLE default.otel_metrics_sum
    ADD PROJECTION IF NOT EXISTS metric_name_time_window (
        SELECT MetricName, TimeUnix, ScopeAttributes, ResourceAttributes, Attributes,
               Flags, AggregationTemporality, Value
        ORDER BY (MetricName, TimeUnix)
    ) WITH SETTINGS (index_granularity = 256);

ALTER TABLE default.otel_metrics_sum
    MATERIALIZE PROJECTION metric_name_time_window;
