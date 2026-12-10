import { describe, expect, it } from "vitest";
import { context, propagation, trace } from "@opentelemetry/api";
import { initTelemetryWithConfig, parseResourceAttributes } from "./telemetry";

describe("web-app telemetry", () => {
  it("parses resource attributes with otterworks clickhouse defaults", () => {
    expect(
      parseResourceAttributes(
        "service.namespace=otterworks,deployment.environment=clickhouse"
      )
    ).toEqual({
      "service.namespace": "otterworks",
      "deployment.environment": "clickhouse",
    });
  });

  it("is a clean no-op when disabled and registers W3C propagator", async () => {
    const handle = initTelemetryWithConfig({
      enabled: false,
      endpoint: "",
      serviceName: "web-app",
    });
    expect(handle.enabled).toBe(false);

    const carrier: Record<string, string> = {};
    const ctx = trace.setSpanContext(context.active(), {
      traceId: "4bf92f3577b34da6a3ce929d0e0e4736",
      spanId: "00f067aa0ba902dd",
      traceFlags: 1,
    });
    propagation.inject(ctx, carrier);
    expect(carrier.traceparent).toBe(
      "00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902dd-01"
    );

    await handle.shutdown();
  });

  it("initializes the exporters with the same-origin OTLP endpoint", async () => {
    const handle = initTelemetryWithConfig({
      enabled: true,
      endpoint: "/otlp",
      serviceName: "web-app",
    });

    expect(handle.enabled).toBe(true);
    await handle.shutdown();
  });
});
