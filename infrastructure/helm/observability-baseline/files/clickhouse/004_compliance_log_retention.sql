-- Audit-service retention takes precedence over log severity.
ALTER TABLE default.otel_logs MODIFY SETTING ttl_only_drop_parts = 0;

ALTER TABLE default.otel_logs MODIFY TTL
    toDateTime(Timestamp) + toIntervalDay(multiIf(
        ServiceName = 'audit-service', 400,
        SeverityNumber BETWEEN 5 AND 8 OR lowerUTF8(SeverityText) = 'debug', 3,
        30
    ));
