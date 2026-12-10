import { context } from '@opentelemetry/api';
import { logs, SeverityNumber } from '@opentelemetry/api-logs';
import {
  CompositePropagator,
  W3CBaggagePropagator,
  W3CTraceContextPropagator,
} from '@opentelemetry/core';
import { OTLPLogExporter } from '@opentelemetry/exporter-logs-otlp-proto';
import { OTLPMetricExporter } from '@opentelemetry/exporter-metrics-otlp-proto';
import { OTLPTraceExporter } from '@opentelemetry/exporter-trace-otlp-proto';
import { ExpressInstrumentation } from '@opentelemetry/instrumentation-express';
import { HttpInstrumentation } from '@opentelemetry/instrumentation-http';
import { IORedisInstrumentation } from '@opentelemetry/instrumentation-ioredis';
import { SocketIoInstrumentation } from '@opentelemetry/instrumentation-socket.io';
import { Resource } from '@opentelemetry/resources';
import { BatchLogRecordProcessor } from '@opentelemetry/sdk-logs';
import { PeriodicExportingMetricReader } from '@opentelemetry/sdk-metrics';
import { NodeSDK } from '@opentelemetry/sdk-node';
import {
  SEMRESATTRS_DEPLOYMENT_ENVIRONMENT,
  SEMRESATTRS_SERVICE_NAME,
  SEMRESATTRS_SERVICE_NAMESPACE,
} from '@opentelemetry/semantic-conventions';
import type pino from 'pino';

let sdk: NodeSDK | null = null;

function isTelemetryEnabled(): boolean {
  if (process.env.OTEL_SDK_DISABLED === 'true') {
    return false;
  }
  return (
    process.env.OTEL_ENABLED === 'true' ||
    Boolean(process.env.OTEL_EXPORTER_OTLP_ENDPOINT)
  );
}

function parseResourceAttributes(raw?: string): Record<string, string> {
  const attrs: Record<string, string> = {};
  if (!raw) {
    return attrs;
  }
  for (const pair of raw.split(',')) {
    const idx = pair.indexOf('=');
    if (idx <= 0) {
      continue;
    }
    const key = pair.slice(0, idx).trim();
    const value = pair.slice(idx + 1).trim();
    if (key && value) {
      attrs[key] = value;
    }
  }
  return attrs;
}

function buildOtlpSignalUrl(baseEndpoint: string, signalPath: string): string {
  const trimmed = baseEndpoint.replace(/\/+$/, '');
  if (trimmed.endsWith(signalPath)) {
    return trimmed;
  }
  return `${trimmed}${signalPath}`;
}

export function initTelemetry(): NodeSDK | null {
  if (sdk || !isTelemetryEnabled()) {
    return sdk;
  }

  const serviceName = process.env.OTEL_SERVICE_NAME || 'collab-service';
  const envAttrs = parseResourceAttributes(process.env.OTEL_RESOURCE_ATTRIBUTES);
  const serviceNamespace = envAttrs['service.namespace'] || 'otterworks';
  const deploymentEnvironment =
    envAttrs['deployment.environment'] ||
    process.env.DEPLOYMENT_ENVIRONMENT ||
    process.env.NODE_ENV ||
    'development';

  const resource = new Resource({
    ...envAttrs,
    [SEMRESATTRS_SERVICE_NAME]: serviceName,
    [SEMRESATTRS_SERVICE_NAMESPACE]: serviceNamespace,
    [SEMRESATTRS_DEPLOYMENT_ENVIRONMENT]: deploymentEnvironment,
  });

  const baseEndpoint = process.env.OTEL_EXPORTER_OTLP_ENDPOINT || 'http://localhost:4318';

  const traceExporter = new OTLPTraceExporter({
    url:
      process.env.OTEL_EXPORTER_OTLP_TRACES_ENDPOINT ||
      buildOtlpSignalUrl(baseEndpoint, '/v1/traces'),
  });

  const metricReader = new PeriodicExportingMetricReader({
    exporter: new OTLPMetricExporter({
      url:
        process.env.OTEL_EXPORTER_OTLP_METRICS_ENDPOINT ||
        buildOtlpSignalUrl(baseEndpoint, '/v1/metrics'),
    }),
    exportIntervalMillis: parseInt(
      process.env.OTEL_METRIC_EXPORT_INTERVAL || '15000',
      10,
    ),
  });

  const logRecordProcessor = new BatchLogRecordProcessor(
    new OTLPLogExporter({
      url:
        process.env.OTEL_EXPORTER_OTLP_LOGS_ENDPOINT ||
        buildOtlpSignalUrl(baseEndpoint, '/v1/logs'),
    }),
  );

  const textMapPropagator = new CompositePropagator({
    propagators: [new W3CTraceContextPropagator(), new W3CBaggagePropagator()],
  });

  sdk = new NodeSDK({
    resource,
    textMapPropagator,
    traceExporter,
    metricReader,
    logRecordProcessor,
    instrumentations: [
      new HttpInstrumentation({
        ignoreIncomingRequestHook: (req) => req.url === '/metrics',
      }),
      new ExpressInstrumentation(),
      new IORedisInstrumentation(),
      new SocketIoInstrumentation(),
    ],
  });

  sdk.start();
  return sdk;
}

export async function shutdownTelemetry(): Promise<void> {
  if (!sdk) {
    return;
  }
  const activeSdk = sdk;
  sdk = null;
  await activeSdk.shutdown();
}

const PINO_LEVEL_TO_OTEL: Record<
  number,
  { severityNumber: SeverityNumber; severityText: string }
> = {
  10: { severityNumber: SeverityNumber.TRACE, severityText: 'TRACE' },
  20: { severityNumber: SeverityNumber.DEBUG, severityText: 'DEBUG' },
  30: { severityNumber: SeverityNumber.INFO, severityText: 'INFO' },
  40: { severityNumber: SeverityNumber.WARN, severityText: 'WARN' },
  50: { severityNumber: SeverityNumber.ERROR, severityText: 'ERROR' },
  60: { severityNumber: SeverityNumber.FATAL, severityText: 'FATAL' },
};

/**
 * Returns a Pino hook that bridges log records to the OpenTelemetry Logs SDK
 * with the active trace/span context while leaving Pino stdout output
 * byte-for-byte unchanged.
 */
export function createOtelPinoHooks(): pino.LoggerOptions['hooks'] {
  return {
    logMethod(inputArgs, method, level) {
      if (isTelemetryEnabled()) {
        try {
          const otelLogger = logs.getLogger('collab-service');
          const mapped = PINO_LEVEL_TO_OTEL[level] || {
            severityNumber: SeverityNumber.INFO,
            severityText: 'INFO',
          };

          let body = '';
          const attributes: Record<string, string | number | boolean> = {
            service: 'collab-service',
          };

          if (typeof inputArgs[0] === 'string') {
            body = inputArgs[0];
          } else if (inputArgs[0] && typeof inputArgs[0] === 'object') {
            const obj = inputArgs[0] as Record<string, unknown>;
            if (typeof inputArgs[1] === 'string') {
              body = inputArgs[1];
            } else if (typeof obj.msg === 'string') {
              body = obj.msg;
            }
            for (const [k, v] of Object.entries(obj)) {
              if (k === 'err' && v instanceof Error) {
                attributes['exception.type'] = v.name;
                attributes['exception.message'] = v.message;
                if (v.stack) {
                  attributes['exception.stacktrace'] = v.stack;
                }
              } else if (
                typeof v === 'string' ||
                typeof v === 'number' ||
                typeof v === 'boolean'
              ) {
                attributes[k] = v;
              }
            }
          }

          otelLogger.emit({
            severityNumber: mapped.severityNumber,
            severityText: mapped.severityText,
            body,
            attributes,
            context: context.active(),
          });
        } catch {
          // Never interfere with application logging.
        }
      }
      return method.apply(this, inputArgs);
    },
  };
}

// Auto-initialize when imported at process startup.
initTelemetry();
