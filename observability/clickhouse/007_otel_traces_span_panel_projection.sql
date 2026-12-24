-- Span latency and count panels filter by service, span kind, and time.
ALTER TABLE default.otel_traces
    ADD PROJECTION IF NOT EXISTS span_panel_service_kind_time (
        SELECT Timestamp, ServiceName, SpanKind, ParentSpanId, Duration
        ORDER BY ServiceName, SpanKind, Timestamp
    );

ALTER TABLE default.otel_traces
    MATERIALIZE PROJECTION span_panel_service_kind_time SETTINGS mutations_sync = 1;
