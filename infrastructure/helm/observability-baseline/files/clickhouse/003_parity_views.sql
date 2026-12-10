-- 003_parity_views.sql
-- Zero-storage SQL compatibility views exposing canonical parity columns and
-- Loki-equivalent labels over ClickStack 2.48's native OTel tables.
-- Raw `default.otel_*` tables remain untouched for HyperDX / ClickStack UI.

CREATE OR REPLACE VIEW default.otterworks_logs_v AS
SELECT
    Timestamp AS timestamp,
    ServiceName AS service_name,
    ResourceAttributes['k8s.namespace.name'] AS k8s_namespace_name,
    ResourceAttributes['k8s.pod.name'] AS k8s_pod_name,
    ResourceAttributes['k8s.container.name'] AS k8s_container_name,
    if(
        ResourceAttributes['k8s.namespace.name'] != '' AND ResourceAttributes['k8s.pod.name'] != '',
        concat(
            ResourceAttributes['k8s.namespace.name'],
            '/',
            ResourceAttributes['k8s.pod.name'],
            ':',
            ResourceAttributes['k8s.container.name']
        ),
        ''
    ) AS instance,
    coalesce(
        nullIf(ResourceAttributes['service.job'], ''),
        nullIf(LogAttributes['job'], ''),
        'otel'
    ) AS job,
    coalesce(
        nullIf(ResourceAttributes['dataset'], ''),
        LogAttributes['dataset']
    ) AS dataset,
    if(SeverityText != '', lower(SeverityText), 'unknown') AS detected_level,
    SeverityText AS severity_text,
    SeverityNumber AS severity_number,
    TraceId AS trace_id,
    SpanId AS span_id,
    coalesce(
        nullIf(LogAttributes['tenant_id'], ''),
        ResourceAttributes['tenant_id']
    ) AS tenant_id,
    LogAttributes['document_id'] AS document_id,
    Body AS body,
    ResourceAttributes AS resource_attributes,
    LogAttributes AS log_attributes
FROM default.otel_logs;

CREATE OR REPLACE VIEW default.otterworks_traces_v AS
SELECT
    Timestamp AS timestamp,
    ServiceName AS service_name,
    ResourceAttributes['k8s.namespace.name'] AS k8s_namespace_name,
    ResourceAttributes['k8s.pod.name'] AS k8s_pod_name,
    ResourceAttributes['k8s.container.name'] AS k8s_container_name,
    coalesce(
        nullIf(ResourceAttributes['dataset'], ''),
        SpanAttributes['dataset']
    ) AS dataset,
    TraceId AS trace_id,
    SpanId AS span_id,
    ParentSpanId AS parent_span_id,
    SpanName AS span_name,
    SpanKind AS span_kind,
    Duration AS duration_ns,
    Duration / 1e6 AS duration_ms,
    StatusCode AS status_code,
    StatusMessage AS status_message,
    coalesce(
        nullIf(SpanAttributes['tenant_id'], ''),
        ResourceAttributes['tenant_id']
    ) AS tenant_id,
    SpanAttributes['document_id'] AS document_id,
    ResourceAttributes AS resource_attributes,
    SpanAttributes AS span_attributes
FROM default.otel_traces;

CREATE OR REPLACE VIEW default.otterworks_metrics_v AS
SELECT
    'gauge' AS signal_type,
    TimeUnix AS timestamp,
    ServiceName AS service_name,
    coalesce(nullIf(ResourceAttributes['service'], ''), ServiceName) AS service,
    ResourceAttributes['language'] AS language,
    ResourceAttributes['tier'] AS tier,
    coalesce(
        nullIf(ResourceAttributes['namespace'], ''),
        ResourceAttributes['k8s.namespace.name']
    ) AS namespace,
    coalesce(
        nullIf(ResourceAttributes['instance'], ''),
        nullIf(ResourceAttributes['k8s.pod.name'], ''),
        nullIf(ResourceAttributes['service.instance.id'], ''),
        ServiceName
    ) AS instance,
    ResourceAttributes['k8s.namespace.name'] AS k8s_namespace_name,
    ResourceAttributes['k8s.pod.name'] AS k8s_pod_name,
    ResourceAttributes['k8s.container.name'] AS k8s_container_name,
    coalesce(
        nullIf(ResourceAttributes['dataset'], ''),
        Attributes['dataset']
    ) AS dataset,
    MetricName AS metric_name,
    MetricUnit AS metric_unit,
    Value AS value,
    toUInt64(1) AS count,
    Attributes AS attributes,
    ResourceAttributes AS resource_attributes,
    `Exemplars.TraceId` AS exemplar_trace_ids,
    `Exemplars.SpanId` AS exemplar_span_ids
FROM default.otel_metrics_gauge
UNION ALL
SELECT
    'sum' AS signal_type,
    TimeUnix AS timestamp,
    ServiceName AS service_name,
    coalesce(nullIf(ResourceAttributes['service'], ''), ServiceName) AS service,
    ResourceAttributes['language'] AS language,
    ResourceAttributes['tier'] AS tier,
    coalesce(
        nullIf(ResourceAttributes['namespace'], ''),
        ResourceAttributes['k8s.namespace.name']
    ) AS namespace,
    coalesce(
        nullIf(ResourceAttributes['instance'], ''),
        nullIf(ResourceAttributes['k8s.pod.name'], ''),
        nullIf(ResourceAttributes['service.instance.id'], ''),
        ServiceName
    ) AS instance,
    ResourceAttributes['k8s.namespace.name'] AS k8s_namespace_name,
    ResourceAttributes['k8s.pod.name'] AS k8s_pod_name,
    ResourceAttributes['k8s.container.name'] AS k8s_container_name,
    coalesce(
        nullIf(ResourceAttributes['dataset'], ''),
        Attributes['dataset']
    ) AS dataset,
    MetricName AS metric_name,
    MetricUnit AS metric_unit,
    Value AS value,
    toUInt64(1) AS count,
    Attributes AS attributes,
    ResourceAttributes AS resource_attributes,
    `Exemplars.TraceId` AS exemplar_trace_ids,
    `Exemplars.SpanId` AS exemplar_span_ids
FROM default.otel_metrics_sum
UNION ALL
SELECT
    'histogram' AS signal_type,
    TimeUnix AS timestamp,
    ServiceName AS service_name,
    coalesce(nullIf(ResourceAttributes['service'], ''), ServiceName) AS service,
    ResourceAttributes['language'] AS language,
    ResourceAttributes['tier'] AS tier,
    coalesce(
        nullIf(ResourceAttributes['namespace'], ''),
        ResourceAttributes['k8s.namespace.name']
    ) AS namespace,
    coalesce(
        nullIf(ResourceAttributes['instance'], ''),
        nullIf(ResourceAttributes['k8s.pod.name'], ''),
        nullIf(ResourceAttributes['service.instance.id'], ''),
        ServiceName
    ) AS instance,
    ResourceAttributes['k8s.namespace.name'] AS k8s_namespace_name,
    ResourceAttributes['k8s.pod.name'] AS k8s_pod_name,
    ResourceAttributes['k8s.container.name'] AS k8s_container_name,
    coalesce(
        nullIf(ResourceAttributes['dataset'], ''),
        Attributes['dataset']
    ) AS dataset,
    MetricName AS metric_name,
    MetricUnit AS metric_unit,
    Sum AS value,
    Count AS count,
    Attributes AS attributes,
    ResourceAttributes AS resource_attributes,
    `Exemplars.TraceId` AS exemplar_trace_ids,
    `Exemplars.SpanId` AS exemplar_span_ids
FROM default.otel_metrics_histogram;
