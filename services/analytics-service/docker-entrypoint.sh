#!/bin/sh
set -eu

# Activate OpenTelemetry Java Agent only when OTEL_ENABLED=true or an OTLP
# endpoint is configured (and OTEL_SDK_DISABLED is not true). Keeps legacy
# Prometheus /metrics and LogstashEncoder stdout JSON unchanged.
OTEL_AGENT_FLAG=""
if [ "${OTEL_SDK_DISABLED:-false}" != "true" ] && { [ "${OTEL_ENABLED:-false}" = "true" ] || [ -n "${OTEL_EXPORTER_OTLP_ENDPOINT:-}" ]; }; then
  export OTEL_SERVICE_NAME="${OTEL_SERVICE_NAME:-analytics-service}"
  export OTEL_EXPORTER_OTLP_PROTOCOL="${OTEL_EXPORTER_OTLP_PROTOCOL:-http/protobuf}"
  export OTEL_PROPAGATORS="${OTEL_PROPAGATORS:-tracecontext,baggage}"
  export OTEL_TRACES_EXPORTER="${OTEL_TRACES_EXPORTER:-otlp}"
  export OTEL_METRICS_EXPORTER="${OTEL_METRICS_EXPORTER:-otlp}"
  export OTEL_LOGS_EXPORTER="${OTEL_LOGS_EXPORTER:-otlp}"
  export OTEL_INSTRUMENTATION_LOGBACK_APPENDER_ENABLED="${OTEL_INSTRUMENTATION_LOGBACK_APPENDER_ENABLED:-true}"
  export OTEL_INSTRUMENTATION_LOGBACK_MDC_ENABLED="${OTEL_INSTRUMENTATION_LOGBACK_MDC_ENABLED:-false}"
  OTEL_AGENT_FLAG="-javaagent:/app/opentelemetry-javaagent.jar"
fi

# shellcheck disable=SC2086
exec java ${JAVA_OPTS:-} ${OTEL_AGENT_FLAG} -jar /app/app.jar "$@"
