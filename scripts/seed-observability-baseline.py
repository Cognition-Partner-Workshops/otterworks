#!/usr/bin/env python3
import argparse
import hashlib
import json
import os
import time
import urllib.request


def attributes(values):
    return [{"key": key, "value": {"stringValue": value}} for key, value in values.items()]


def fixture(start_ns, stop_ns, points, service, seed_run=None):
    logs, spans, gauges, streams = [], [], [], {"log": [], "trace": [], "metric": []}
    for index in range(points):
        ts = start_ns + (stop_ns - start_ns) * index // points
        digest = hashlib.sha256(f"{ts}:{service}".encode()).hexdigest()
        trace, span = digest[:32], digest[32:48]
        latency = 16 + index % 409
        ids = {
            "tenant_id": f"fixture-{index % 97:02}",
            "document_id": digest[48:],
            "trace_id": trace,
            "dataset": "synthetic",
        }
        attrs = attributes(ids)
        body = {**ids, "event": "document_listed", "latency_ms": latency}
        logs.append({
            "timeUnixNano": str(ts), "severityText": "INFO", "severityNumber": 9,
            "traceId": trace, "spanId": span, "attributes": attrs,
            "body": {"stringValue": json.dumps(body)},
        })
        spans.append({
            "traceId": trace, "spanId": span, "name": "GET /api/v1/documents/",
            "startTimeUnixNano": str(ts), "endTimeUnixNano": str(ts + latency * 1_000_000),
            "kind": 2, "attributes": attrs, "status": {"code": 1},
        })
        gauges.append({"timeUnixNano": str(ts), "asDouble": latency, "attributes": attrs})
        for signal in streams:
            streams[signal].append([str(ts), json.dumps({**body, "signal": signal})])
    resource = {"attributes": attributes({"service.name": service, "dataset": "synthetic"})}
    metric = {"name": "fixture.document.latency", "unit": "ms", "gauge": {"dataPoints": gauges}}
    def loki_stream(signal):
        labels = {"dataset": "synthetic", "service_name": service, "signal": signal}
        if seed_run:
            labels["seed_run"] = seed_run
        return labels

    return {
        "logs": {"resourceLogs": [{"resource": resource, "scopeLogs": [{"logRecords": logs}]}]},
        "traces": {"resourceSpans": [{"resource": resource, "scopeSpans": [{"spans": spans}]}]},
        "metrics": {"resourceMetrics": [{"resource": resource, "scopeMetrics": [{"metrics": [metric]}]}]},
    }, {
        "streams": [
            {"stream": loki_stream(signal), "values": values}
            for signal, values in streams.items()
        ]
    }


def post(url, body, token=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = token
    request = urllib.request.Request(url, data=json.dumps(body).encode(), headers=headers)
    with urllib.request.urlopen(request, timeout=20) as result:
        response = result.read()
        status = json.loads(response).get("partialSuccess", {}) if response else {}
        if any(int(value) for key, value in status.items() if key.startswith("rejected")):
            raise RuntimeError(f"OTLP rejected a batch at {url}: {status}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--loki", required=True)
    parser.add_argument("--otlp", required=True)
    parser.add_argument("--days", type=int, default=7, choices=range(1, 8))
    parser.add_argument("--points-per-hour", type=int, default=100)
    parser.add_argument("--seed-run", default=None)
    args = parser.parse_args()
    if not 1 <= args.points_per_hour <= 1000:
        parser.error("--points-per-hour must be between 1 and 1000")
    seed_run = args.seed_run or f"run-{time.time_ns()}"
    hour = 3_600 * 10**9
    end = time.time_ns() // hour * hour
    for ts in range(end - args.days * 24 * hour, end, hour):
        otlp, loki = fixture(ts, ts + hour, args.points_per_hour, "document-service-fixture", seed_run=seed_run)
        # Push to Loki first so any stream/order rejection aborts before writing to ClickStack.
        post(f"{args.loki}/loki/api/v1/push", loki)
        for signal, payload in otlp.items():
            post(f"{args.otlp}/v1/{signal}", payload, os.environ.get("OTLP_INGEST_TOKEN"))
    total = args.days * 24 * args.points_per_hour
    print(f"Accepted {total} rows per signal: logs, traces, metrics (Loki JSON and ClickStack OTLP)")


if __name__ == "__main__":
    main()
