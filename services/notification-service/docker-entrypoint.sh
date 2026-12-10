#!/bin/sh
set -eu

if [ "${OTEL_SDK_DISABLED:-false}" != "true" ] && { [ "${OTEL_ENABLED:-false}" = "true" ] || [ -n "${OTEL_EXPORTER_OTLP_ENDPOINT:-}" ]; }; then
  export OTEL_SERVICE_NAME="${OTEL_SERVICE_NAME:-notification-service}"
  export OTEL_EXPORTER_OTLP_PROTOCOL="${OTEL_EXPORTER_OTLP_PROTOCOL:-http/protobuf}"
  export OTEL_PROPAGATORS="${OTEL_PROPAGATORS:-tracecontext,baggage}"
  export OTEL_TRACES_EXPORTER="${OTEL_TRACES_EXPORTER:-otlp}"
  export OTEL_METRICS_EXPORTER="${OTEL_METRICS_EXPORTER:-otlp}"
  export OTEL_LOGS_EXPORTER="${OTEL_LOGS_EXPORTER:-otlp}"
  export OTEL_INSTRUMENTATION_LOGBACK_APPENDER_ENABLED="${OTEL_INSTRUMENTATION_LOGBACK_APPENDER_ENABLED:-true}"
  export OTEL_INSTRUMENTATION_LOGBACK_MDC_ENABLED="${OTEL_INSTRUMENTATION_LOGBACK_MDC_ENABLED:-false}"
  export OTEL_INSTRUMENTATION_MICROMETER_ENABLED="${OTEL_INSTRUMENTATION_MICROMETER_ENABLED:-true}"
  exec java -javaagent:/opt/otel/opentelemetry-javaagent.jar -jar /app/app.jar "$@"
fi

exec java -jar /app/app.jar "$@"
