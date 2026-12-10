# frozen_string_literal: true

# OpenTelemetry traces, metrics and logs over OTLP/HTTP (protobuf). Off unless
# OTEL_EXPORTER_OTLP_ENDPOINT is set; service.name, resource attributes and
# propagators (default tracecontext,baggage) come from the standard OTEL_* env.
# This is an additional export path: /metrics and the stdout log format stay as they are.
if ENV['OTEL_EXPORTER_OTLP_ENDPOINT'].present? && ENV['OTEL_SDK_DISABLED'] != 'true'
  require 'opentelemetry/sdk'
  require 'opentelemetry-metrics-sdk'
  require 'opentelemetry-logs-sdk'
  require 'opentelemetry/exporter/otlp'
  require 'opentelemetry/exporter/otlp_metrics'
  require 'opentelemetry/exporter/otlp_logs'
  require 'opentelemetry/instrumentation/rack'
  require 'opentelemetry/instrumentation/rails'
  require 'opentelemetry/instrumentation/active_model_serializers'
  require 'opentelemetry/instrumentation/pg'
  require 'opentelemetry/instrumentation/redis'
  require 'opentelemetry/instrumentation/sidekiq'
  require 'opentelemetry/instrumentation/net/http'
  require 'opentelemetry/instrumentation/logger'

  OpenTelemetry::SDK.configure do |c|
    c.service_name = ENV.fetch('OTEL_SERVICE_NAME', 'admin-service')
    # SDK diagnostics go to stderr so the legacy stdout log stream gains no lines.
    c.logger = ::Logger.new($stderr, level: ::Logger::WARN)
    c.use 'OpenTelemetry::Instrumentation::Rack'
    c.use 'OpenTelemetry::Instrumentation::Rails'
    c.use 'OpenTelemetry::Instrumentation::ActiveModelSerializers'
    c.use 'OpenTelemetry::Instrumentation::PG'
    c.use 'OpenTelemetry::Instrumentation::Redis'
    c.use 'OpenTelemetry::Instrumentation::Sidekiq'
    c.use 'OpenTelemetry::Instrumentation::Net::HTTP'
    # Bridges Rails.logger records (with trace_id/span_id) to OTLP logs.
    c.use 'OpenTelemetry::Instrumentation::Logger'
  end

  # The Action Pack railtie that adds this middleware loads after before_initialize has run,
  # so add the Rack server span (and W3C context extraction) here.
  Rails.application.config.middleware.insert_before(
    0, *OpenTelemetry::Instrumentation::Rack::Instrumentation.instance.middleware_args
  )

  request_duration = OpenTelemetry.meter_provider
                                  .meter('admin-service')
                                  .create_histogram('http.server.request.duration', unit: 's',
                                                                                    description: 'Duration of HTTP server requests')

  ActiveSupport::Notifications.subscribe('process_action.action_controller') do |event|
    payload = event.payload
    status = payload[:status] || (payload[:exception] ? 500 : 0)
    request_duration.record(
      event.duration / 1000.0,
      attributes: {
        'http.request.method' => payload[:method].to_s,
        'http.route' => "#{payload[:controller]}##{payload[:action]}",
        'http.response.status_code' => status.to_i
      }
    )
  end
end
