import { context, metrics, propagation, trace } from '@opentelemetry/api';
import { logs, SeverityNumber } from '@opentelemetry/api-logs';
import { ZoneContextManager } from '@opentelemetry/context-zone';
import { CompositePropagator, W3CBaggagePropagator, W3CTraceContextPropagator } from '@opentelemetry/core';
import { OTLPLogExporter } from '@opentelemetry/exporter-logs-otlp-proto';
import { OTLPMetricExporter } from '@opentelemetry/exporter-metrics-otlp-proto';
import { OTLPTraceExporter } from '@opentelemetry/exporter-trace-otlp-proto';
import { registerInstrumentations } from '@opentelemetry/instrumentation';
import { DocumentLoadInstrumentation } from '@opentelemetry/instrumentation-document-load';
import { FetchInstrumentation } from '@opentelemetry/instrumentation-fetch';
import { XMLHttpRequestInstrumentation } from '@opentelemetry/instrumentation-xml-http-request';
import { resourceFromAttributes } from '@opentelemetry/resources';
import { BatchLogRecordProcessor, LoggerProvider } from '@opentelemetry/sdk-logs';
import { MeterProvider, PeriodicExportingMetricReader } from '@opentelemetry/sdk-metrics';
import { BatchSpanProcessor, TracerProvider } from '@opentelemetry/sdk-trace';

// Same-origin OTLP/HTTP (protobuf) path; nginx proxies it to the tenant collector.
const OTLP_PATH = '/otlp/v1';
const OTLP_URL_PATTERN = /\/otlp\/v1\//;

function otlpUrl(signal: 'traces' | 'metrics' | 'logs'): string {
  return new URL(`${OTLP_PATH}/${signal}`, window.location.origin).href;
}

function describe(value: unknown): string {
  if (value instanceof Error) {
    return value.stack || `${value.name}: ${value.message}`;
  }
  if (typeof value === 'string') {
    return value;
  }
  try {
    return JSON.stringify(value);
  } catch {
    return String(value);
  }
}

export function startTelemetry(attributes: Record<string, string>): void {
  const resource = resourceFromAttributes(attributes);
  const serviceName = attributes['service.name'];

  const tracerProvider = new TracerProvider({
    resource,
    spanProcessors: [new BatchSpanProcessor({ exporter: new OTLPTraceExporter({ url: otlpUrl('traces') }) })],
  });
  trace.setGlobalTracerProvider(tracerProvider);
  context.setGlobalContextManager(new ZoneContextManager().enable());
  propagation.setGlobalPropagator(
    new CompositePropagator({ propagators: [new W3CTraceContextPropagator(), new W3CBaggagePropagator()] }),
  );

  const meterProvider = new MeterProvider({
    resource,
    readers: [
      new PeriodicExportingMetricReader({
        exporter: new OTLPMetricExporter({ url: otlpUrl('metrics') }),
        exportIntervalMillis: 30000,
      }),
    ],
  });
  metrics.setGlobalMeterProvider(meterProvider);

  const loggerProvider = new LoggerProvider({
    resource,
    processors: [new BatchLogRecordProcessor({ exporter: new OTLPLogExporter({ url: otlpUrl('logs') }) })],
  });
  logs.setGlobalLoggerProvider(loggerProvider);

  // Same-origin /api calls carry W3C traceparent/baggage, so browser spans join backend traces.
  registerInstrumentations({
    tracerProvider,
    meterProvider,
    instrumentations: [
      new DocumentLoadInstrumentation(),
      new FetchInstrumentation({ ignoreUrls: [OTLP_URL_PATTERN] }),
      new XMLHttpRequestInstrumentation({ ignoreUrls: [OTLP_URL_PATTERN] }),
    ],
  });

  recordPerformanceMetrics(meterProvider.getMeter(serviceName));
  bridgeErrorsToLogs(loggerProvider.getLogger(serviceName));

  const flush = () => {
    void tracerProvider.forceFlush();
    void meterProvider.forceFlush();
    void loggerProvider.forceFlush();
  };
  window.addEventListener('pagehide', flush);
  document.addEventListener('visibilitychange', () => {
    if (document.visibilityState === 'hidden') {
      flush();
    }
  });
}

function recordPerformanceMetrics(meter: ReturnType<MeterProvider['getMeter']>): void {
  if (typeof PerformanceObserver === 'undefined') {
    return;
  }
  const pageLoad = meter.createHistogram('browser.page_load.duration', {
    unit: 's',
    description: 'Time from navigation start to the end of the load event',
  });
  const apiDuration = meter.createHistogram('http.client.request.duration', {
    unit: 's',
    description: 'Duration of /api requests made by the browser',
  });

  new PerformanceObserver(list => {
    for (const entry of list.getEntries() as PerformanceNavigationTiming[]) {
      if (entry.loadEventEnd > 0) {
        pageLoad.record(entry.loadEventEnd / 1000);
      }
    }
  }).observe({ type: 'navigation', buffered: true });

  new PerformanceObserver(list => {
    for (const entry of list.getEntries() as PerformanceResourceTiming[]) {
      if (new URL(entry.name, window.location.origin).pathname.startsWith('/api/')) {
        apiDuration.record(entry.duration / 1000, { 'url.scheme': window.location.protocol.replace(':', '') });
      }
    }
  }).observe({ type: 'resource', buffered: true });
}

function bridgeErrorsToLogs(logger: ReturnType<LoggerProvider['getLogger']>): void {
  // Log records carry the active span's trace_id/span_id.
  const emit = (body: string, attributes: Record<string, string> = {}) =>
    logger.emit({
      severityNumber: SeverityNumber.ERROR,
      severityText: 'ERROR',
      body,
      attributes,
      context: context.active(),
    });

  const consoleError = console.error.bind(console);
  console.error = (...args: unknown[]) => {
    emit(args.map(describe).join(' '), { 'log.source': 'console.error' });
    consoleError(...args);
  };
  window.addEventListener('error', event =>
    emit(event.error ? describe(event.error) : event.message, { 'log.source': 'window.error' }),
  );
  window.addEventListener('unhandledrejection', event =>
    emit(describe(event.reason), { 'log.source': 'unhandledrejection' }),
  );
}
