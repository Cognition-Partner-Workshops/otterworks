-- Provide finer marks for short ClickStack counter windows without changing the base table layout.
ALTER TABLE default.otel_metrics_sum
    ADD PROJECTION IF NOT EXISTS counter_metric_time
    (
        SELECT ServiceName, MetricName, TimeUnix, ScopeAttributes, ResourceAttributes,
               Attributes, Flags, Value, AggregationTemporality
        ORDER BY (MetricName, ServiceName, toStartOfHour(TimeUnix), cityHash64(Attributes), TimeUnix)
    )
    WITH SETTINGS (index_granularity = 512);

ALTER TABLE default.otel_metrics_sum
    MATERIALIZE PROJECTION counter_metric_time;
