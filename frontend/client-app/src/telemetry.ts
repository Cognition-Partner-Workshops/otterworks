import { context, metrics, propagation, trace } from "@opentelemetry/api";
import { SeverityNumber, logs } from "@opentelemetry/api-logs";
import { ZoneContextManager } from "@opentelemetry/context-zone";
import {
  CompositePropagator,
  W3CBaggagePropagator,
  W3CTraceContextPropagator,
} from "@opentelemetry/core";
import { OTLPLogExporter } from "@opentelemetry/exporter-logs-otlp-proto";
import { OTLPMetricExporter } from "@opentelemetry/exporter-metrics-otlp-proto";
import { OTLPTraceExporter } from "@opentelemetry/exporter-trace-otlp-proto";
import { registerInstrumentations } from "@opentelemetry/instrumentation";
import { DocumentLoadInstrumentation } from "@opentelemetry/instrumentation-document-load";
import { FetchInstrumentation } from "@opentelemetry/instrumentation-fetch";
import { XMLHttpRequestInstrumentation } from "@opentelemetry/instrumentation-xml-http-request";
import { Resource } from "@opentelemetry/resources";
import {
  BatchLogRecordProcessor,
  LoggerProvider,
} from "@opentelemetry/sdk-logs";
import {
  MeterProvider,
  PeriodicExportingMetricReader,
} from "@opentelemetry/sdk-metrics";
import {
  BatchSpanProcessor,
  WebTracerProvider,
} from "@opentelemetry/sdk-trace-web";

export interface OtelBrowserConfig {
  enabled: boolean;
  endpoint: string;
  serviceName: string;
  resourceAttributes?: string;
}

export interface TelemetryHandle {
  enabled: boolean;
  shutdown: () => Promise<void>;
}

const DEFAULT_CONFIG_URL = "/otel-config.json";

export function parseResourceAttributes(raw?: string): Record<string, string> {
  const attrs: Record<string, string> = {
    "service.namespace": "otterworks",
    "deployment.environment": "clickhouse",
  };
  if (!raw) return attrs;
  for (const pair of raw.split(",")) {
    const idx = pair.indexOf("=");
    if (idx <= 0) continue;
    const key = pair.slice(0, idx).trim();
    const value = pair.slice(idx + 1).trim();
    if (key && value) {
      attrs[key] = value;
    }
  }
  return attrs;
}

export function initTelemetryWithConfig(
  cfg: OtelBrowserConfig
): TelemetryHandle {
  propagation.setGlobalPropagator(
    new CompositePropagator({
      propagators: [
        new W3CTraceContextPropagator(),
        new W3CBaggagePropagator(),
      ],
    })
  );

  if (!cfg.enabled || !cfg.endpoint) {
    return { enabled: false, shutdown: async () => {} };
  }

  const baseEndpoint = new URL(cfg.endpoint, globalThis.location?.href)
    .href.replace(/\/+$/, "");
  const resource = new Resource({
    "service.name": cfg.serviceName || "web-app",
    ...parseResourceAttributes(cfg.resourceAttributes),
  });

  const tracerProvider = new WebTracerProvider({
    resource,
    spanProcessors: [
      new BatchSpanProcessor(
        new OTLPTraceExporter({ url: `${baseEndpoint}/v1/traces` })
      ),
    ],
  });
  tracerProvider.register({
    contextManager: new ZoneContextManager(),
    propagator: new CompositePropagator({
      propagators: [
        new W3CTraceContextPropagator(),
        new W3CBaggagePropagator(),
      ],
    }),
  });

  const meterProvider = new MeterProvider({
    resource,
    readers: [
      new PeriodicExportingMetricReader({
        exporter: new OTLPMetricExporter({ url: `${baseEndpoint}/v1/metrics` }),
        exportIntervalMillis: 15000,
      }),
    ],
  });
  metrics.setGlobalMeterProvider(meterProvider);

  const loggerProvider = new LoggerProvider({ resource });
  loggerProvider.addLogRecordProcessor(
    new BatchLogRecordProcessor(
      new OTLPLogExporter({ url: `${baseEndpoint}/v1/logs` })
    )
  );
  logs.setGlobalLoggerProvider(loggerProvider);

  registerInstrumentations({
    tracerProvider,
    meterProvider,
    instrumentations: [
      new DocumentLoadInstrumentation(),
      new FetchInstrumentation({
        propagateTraceHeaderCorsUrls: [/.*/],
        ignoreUrls: [/\/otlp\/v1\//, /\/otel-config\.json$/],
      }),
      new XMLHttpRequestInstrumentation({
        propagateTraceHeaderCorsUrls: [/.*/],
        ignoreUrls: [/\/otlp\/v1\//, /\/otel-config\.json$/],
      }),
    ],
  });

  const meter = meterProvider.getMeter("web-app");
  const pageViews = meter.createCounter("browser.page_views", {
    description: "Number of SPA initial page loads",
  });
  pageViews.add(1, {
    "url.path":
      typeof window !== "undefined" ? window.location.pathname : "/",
  });

  const otelLogger = loggerProvider.getLogger("web-app");
  const emitLog = (
    severityNumber: SeverityNumber,
    severityText: string,
    body: string
  ) => {
    const activeCtx = context.active();
    const spanCtx = trace.getSpan(activeCtx)?.spanContext();
    otelLogger.emit({
      severityNumber,
      severityText,
      body,
      context: activeCtx,
      attributes: spanCtx
        ? {
            trace_id: spanCtx.traceId,
            span_id: spanCtx.spanId,
          }
        : undefined,
    });
  };

  if (typeof window !== "undefined") {
    const origError = console.error.bind(console);
    console.error = (...args: unknown[]) => {
      emitLog(
        SeverityNumber.ERROR,
        "ERROR",
        args.map((a) => String(a)).join(" ")
      );
      origError(...args);
    };

    const origWarn = console.warn.bind(console);
    console.warn = (...args: unknown[]) => {
      emitLog(
        SeverityNumber.WARN,
        "WARN",
        args.map((a) => String(a)).join(" ")
      );
      origWarn(...args);
    };

    window.addEventListener("error", (ev) => {
      emitLog(SeverityNumber.ERROR, "ERROR", ev.message || "window error");
    });
    window.addEventListener("unhandledrejection", (ev) => {
      emitLog(
        SeverityNumber.ERROR,
        "ERROR",
        `unhandledrejection: ${String(ev.reason)}`
      );
    });
  }

  emitLog(SeverityNumber.INFO, "INFO", "web-app telemetry initialized");

  return {
    enabled: true,
    shutdown: async () => {
      await Promise.allSettled([
        tracerProvider.shutdown(),
        meterProvider.shutdown(),
        loggerProvider.shutdown(),
      ]);
    },
  };
}

let started = false;

export async function initTelemetry(): Promise<TelemetryHandle> {
  if (started || typeof window === "undefined") {
    return { enabled: false, shutdown: async () => {} };
  }
  started = true;
  try {
    const res = await fetch(DEFAULT_CONFIG_URL, { cache: "no-store" });
    if (!res.ok) {
      return initTelemetryWithConfig({
        enabled: false,
        endpoint: "",
        serviceName: "web-app",
      });
    }
    const cfg = (await res.json()) as OtelBrowserConfig;
    return initTelemetryWithConfig(cfg);
  } catch {
    return initTelemetryWithConfig({
      enabled: false,
      endpoint: "",
      serviceName: "web-app",
    });
  }
}
