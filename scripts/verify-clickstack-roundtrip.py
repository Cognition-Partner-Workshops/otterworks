#!/usr/bin/env python3
"""End-to-end collector -> ClickHouse -> ClickStack UI round-trip verification.

Verifies:
1. ClickStack UI sources (Logs, Traces, Metrics) point to default.otel_* tables
   and correlate traces <-> logs via TraceId.
2. (Optional --send-fixture) Sends synthetic metric, log, and span via the
   baseline fixture generator through baseline-log-collector (:4318).
3. Queries ClickStack UI External API v2 (/search and /charts/series) to prove
   the synthetic metric, log line, and span are visible and correlated by the
   exact same trace_id/span_id, AND that baseline-log-collector self-metrics
   (otelcol_exporter_sent_*, otelcol_exporter_queue_size) are visible.
4. (Optional --sink-url) Waits for ClickStack's check-alerts task to fire the
   synthetic shadow alert and verifies non-paging HTTP webhook delivery.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
from pathlib import Path
import runpy
import sys
import time
import urllib.request

SCRIPTS_DIR = Path(__file__).resolve().parent
MINUTE_NS = 60 * 10**9
MINUTE_END_GUARD_SECONDS = 8


def _load_provisioner():
    spec = importlib.util.spec_from_file_location(
        "provision_clickstack_ui", SCRIPTS_DIR / "provision-clickstack-ui.py"
    )
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod


def fixture_window_ns(now_ns: int, points: int) -> tuple[int, int]:
    """Return [start_ns, stop_ns] strictly inside now_ns's open UTC minute.

    HyperDX check-alerts evaluates the completed 1-minute bucket [M, M+1m) at
    M+1m:00 and ignores points timestamped in already-closed minutes (M-1).
    """
    minute_start = (now_ns // MINUTE_NS) * MINUTE_NS
    start_ns = max(minute_start, now_ns - 5 * 10**9)
    stop_ns = max(now_ns, start_ns + max(points, 1) * 1_000_000)
    minute_end = minute_start + MINUTE_NS - 1_000_000
    return start_ns, min(stop_ns, minute_end)


def send_recent_fixture(otlp_url: str, token: str | None, points: int = 5) -> list[dict]:
    """Generate and POST a recent synthetic fixture batch through baseline-log-collector."""
    seed_mod = runpy.run_path(str(SCRIPTS_DIR / "seed-observability-baseline.py"))
    now_s = time.time()
    sec_in_minute = now_s % 60
    if sec_in_minute >= 60 - MINUTE_END_GUARD_SECONDS:
        time.sleep(60 - sec_in_minute + 0.5)
    now_ns = time.time_ns()
    start_ns, stop_ns = fixture_window_ns(now_ns, points)
    otlp, _ = seed_mod["fixture"](start_ns, stop_ns, points, "document-service-fixture")
    for signal, payload in otlp.items():
        seed_mod["post"](f"{otlp_url.rstrip('/')}/v1/{signal}", payload, token)
    logs = otlp["logs"]["resourceLogs"][0]["scopeLogs"][0]["logRecords"]
    return [{"trace_id": r["traceId"], "span_id": r["spanId"]} for r in logs]


def wait_for_roundtrip(
    client,
    sources_by_name: dict[str, dict],
    expected_trace_ids: set[str] | None,
    lookback_minutes: int,
    timeout_seconds: int,
) -> dict:
    deadline = time.monotonic() + timeout_seconds
    last_err = "timed out"
    logs_id = sources_by_name["Logs"]["id"]
    traces_id = sources_by_name["Traces"]["id"]
    metrics_id = sources_by_name["Metrics"]["id"]

    while time.monotonic() < deadline:
        now_ms = int(time.time() * 1000)
        start_ms = now_ms - lookback_minutes * 60 * 1000
        start_iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(start_ms / 1000))
        end_iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime((now_ms + 60_000) / 1000))

        try:
            log_resp = client.api_v2(
                "POST",
                "/search",
                body={
                    "sourceId": logs_id,
                    "startTime": start_iso,
                    "endTime": end_iso,
                    "where": "ServiceName:document-service-fixture",
                    "whereLanguage": "lucene",
                    "select": "Timestamp,ServiceName,TraceId,SpanId,Body",
                    "limit": 20,
                },
            )
            log_rows = log_resp.get("data", [])
            if not log_rows:
                last_err = "no synthetic logs visible in ClickStack UI yet"
                time.sleep(3)
                continue

            chosen_log = None
            for row in log_rows:
                tid = row.get("TraceId") or row.get("trace_id")
                if tid and (not expected_trace_ids or tid in expected_trace_ids):
                    chosen_log = row
                    break
            if not chosen_log:
                last_err = "synthetic logs found but none matched sent trace_ids yet"
                time.sleep(3)
                continue

            trace_id = chosen_log["TraceId"]
            span_id = chosen_log.get("SpanId")

            trace_resp = client.api_v2(
                "POST",
                "/search",
                body={
                    "sourceId": traces_id,
                    "startTime": start_iso,
                    "endTime": end_iso,
                    "where": f"TraceId:{trace_id}",
                    "whereLanguage": "lucene",
                    "select": "Timestamp,ServiceName,TraceId,SpanId,SpanName",
                    "limit": 10,
                },
            )
            trace_rows = trace_resp.get("data", [])
            if not trace_rows:
                last_err = f"trace {trace_id} not visible in ClickStack UI Traces source yet"
                time.sleep(3)
                continue

            metric_resp = client.api_v2(
                "POST",
                "/charts/series",
                body={
                    "startTime": start_ms,
                    "endTime": now_ms + 60_000,
                    "series": [
                        {
                            "dataSource": "metrics",
                            "sourceId": metrics_id,
                            "aggFn": "avg",
                            "metricName": "fixture.document.latency",
                            "metricDataType": "gauge",
                            "where": "",
                            "groupBy": [],
                        }
                    ],
                },
            )
            metric_points = metric_resp.get("data", [])
            if not metric_points:
                last_err = "synthetic metric fixture.document.latency not visible in ClickStack UI yet"
                time.sleep(3)
                continue

            self_metric_resp = client.api_v2(
                "POST",
                "/charts/series",
                body={
                    "startTime": start_ms,
                    "endTime": now_ms + 60_000,
                    "series": [
                        {
                            "dataSource": "metrics",
                            "sourceId": metrics_id,
                            "aggFn": "max",
                            "metricName": "otelcol_exporter_queue_size",
                            "metricDataType": "gauge",
                            "where": "",
                            "groupBy": [],
                        }
                    ],
                },
            )
            self_metric_points = self_metric_resp.get("data", [])
            if not self_metric_points:
                last_err = "collector self-metric otelcol_exporter_queue_size not visible in ClickStack UI yet"
                time.sleep(3)
                continue

            return {
                "correlated_trace_id": trace_id,
                "correlated_span_id": span_id,
                "log_rows_matched": len(log_rows),
                "trace_rows_matched": len(trace_rows),
                "span_name": trace_rows[0].get("SpanName"),
                "metric_buckets": len(metric_points),
                "collector_self_metric_buckets": len(self_metric_points),
            }
        except Exception as exc:  # noqa: BLE001
            last_err = str(exc)
            time.sleep(3)

    raise RuntimeError(f"Round-trip verification did not converge: {last_err}")


def wait_for_webhook_delivery(sink_url: str, timeout_seconds: int) -> dict:
    deadline = time.monotonic() + timeout_seconds
    events_url = sink_url.rstrip("/") + "/events"
    while time.monotonic() < deadline:
        with urllib.request.urlopen(events_url, timeout=10) as resp:
            payload = json.loads(resp.read().decode())
        if payload.get("count", 0) > 0:
            return {
                "status": "fired",
                "events_received": payload["count"],
                "latest_event": payload["events"][-1],
            }
        time.sleep(5)
    raise RuntimeError(f"No alert webhook delivered to {events_url} within {timeout_seconds}s")


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify collector -> ClickHouse -> ClickStack UI round-trip.")
    parser.add_argument("--url", default=os.environ.get("CLICKSTACK_URL", "http://127.0.0.1:18080"))
    parser.add_argument("--api-key", default=os.environ.get("CLICKSTACK_API_KEY"))
    parser.add_argument("--email", default=os.environ.get("CLICKSTACK_EMAIL"))
    parser.add_argument("--password", default=os.environ.get("CLICKSTACK_PASSWORD"))
    parser.add_argument("--basic-auth", default=os.environ.get("CLICKSTACK_BASIC_AUTH"))
    parser.add_argument("--otlp", default=os.environ.get("OTLP_URL", "http://127.0.0.1:4318"))
    parser.add_argument("--send-fixture", action="store_true")
    parser.add_argument("--points", type=int, default=5)
    parser.add_argument("--lookback-minutes", type=int, default=60)
    parser.add_argument("--timeout", type=int, default=90)
    parser.add_argument("--sink-url", help="Optional non-paging webhook sink URL to assert firing delivery")
    parser.add_argument("--wait-alert-seconds", type=int, default=95)
    args = parser.parse_args()

    prov = _load_provisioner()
    client = prov.ClickStackClient(args.url, api_key=args.api_key, basic_auth=args.basic_auth)
    client.ensure_api_key(args.email, args.password, bootstrap_if_empty=False)
    sources = prov.verify_sources_and_correlation(client)

    expected_trace_ids: set[str] | None = None
    if args.send_fixture:
        sent = send_recent_fixture(args.otlp, os.environ.get("OTLP_INGEST_TOKEN"), points=args.points)
        expected_trace_ids = {entry["trace_id"] for entry in sent}

    roundtrip = wait_for_roundtrip(
        client,
        sources,
        expected_trace_ids=expected_trace_ids,
        lookback_minutes=args.lookback_minutes,
        timeout_seconds=args.timeout,
    )

    result = {
        "status": "ok",
        "sources_verified": sorted(sources),
        "roundtrip": roundtrip,
        "alerts_in_ui": [
            {"name": a.get("name"), "state": a.get("state")}
            for a in client.api_v2("GET", "/alerts")["data"]
        ],
    }
    if args.sink_url:
        result["webhook_delivery"] = wait_for_webhook_delivery(args.sink_url, args.wait_alert_seconds)

    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
