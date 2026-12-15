#!/usr/bin/env python3
"""Integration abuse tests for the web-app same-origin OTLP nginx proxy.

Run against a running web-app nginx container (with OTEL_BROWSER_ENABLED=true
and an upstream echo/collector server):
  python3 frontend/client-app/nginx/test_otlp_proxy.py --url http://127.0.0.1:13000

Also supports verifying the default-disabled mode:
  python3 frontend/client-app/nginx/test_otlp_proxy.py --url http://127.0.0.1:13001 --expect-disabled
Add --metrics-url http://127.0.0.1:9113 to check the web-app exporter sidecar.

Before starting the collector, verify nginx is ready despite missing collector DNS:
  python3 frontend/client-app/nginx/test_otlp_proxy.py --url http://127.0.0.1:13000 --expect-upstream-unavailable
"""

import argparse
import concurrent.futures
import http.client
import json
import sys
import time
import urllib.parse


def request(
    base_url: str,
    method: str,
    path: str,
    body: bytes = b"",
    headers: dict[str, str] | None = None,
    timeout: float = 5.0,
) -> tuple[int, bytes, dict[str, str]]:
    parsed = urllib.parse.urlparse(base_url)
    host = parsed.hostname or "127.0.0.1"
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    conn = http.client.HTTPConnection(host, port, timeout=timeout)
    req_headers = {"Host": f"{host}:{port}"}
    if headers:
        req_headers.update(headers)
    try:
        conn.request(method, path, body=body, headers=req_headers)
        resp = conn.getresponse()
        data = resp.read()
        resp_headers = {k.lower(): v for k, v in resp.getheaders()}
        return resp.status, data, resp_headers
    finally:
        conn.close()


def check_disabled(base_url: str) -> None:
    status, data, _ = request(base_url, "GET", "/otel-config.json")
    assert status == 200, f"expected 200 for /otel-config.json, got {status}"
    cfg = json.loads(data)
    assert cfg["enabled"] is False, f"expected enabled=false by default, got {cfg}"

    parsed = urllib.parse.urlparse(base_url)
    origin = f"{parsed.scheme}://{parsed.netloc}"
    for sig in ("traces", "metrics", "logs"):
        status, _, _ = request(
            base_url,
            "POST",
            f"/otlp/v1/{sig}",
            body=b"{}",
            headers={"Content-Type": "application/json", "Origin": origin},
        )
        assert status == 404, f"expected 404 when disabled on /otlp/v1/{sig}, got {status}"
    print("PASS: disabled-by-default checks (/otel-config.json enabled=false, /otlp/v1/* -> 404)")


def check_enabled(base_url: str, expected_app: str) -> None:
    parsed = urllib.parse.urlparse(base_url)
    origin = f"{parsed.scheme}://{parsed.netloc}"
    valid_headers = {
        "Content-Type": "application/x-protobuf",
        "Origin": origin,
    }

    # 1. Valid POST to all three exact endpoints (protobuf and json)
    for sig in ("traces", "metrics", "logs"):
        status, data, _ = request(
            base_url, "POST", f"/otlp/v1/{sig}", body=b"\x0a\x00", headers=valid_headers
        )
        assert status == 200, f"valid POST /otlp/v1/{sig} failed: {status} {data!r}"
        # If upstream is an echo server returning JSON headers, verify header injection/stripping
        try:
            echo = json.loads(data)
            if isinstance(echo, dict) and "headers" in echo:
                hdrs = {k.lower(): v for k, v in echo["headers"].items()}
                assert hdrs.get("x-otterworks-browser-app") == expected_app, (
                    f"expected X-Otterworks-Browser-App={expected_app}, got {hdrs}"
                )
                assert not hdrs.get("x-forwarded-for"), f"X-Forwarded-For leaked: {hdrs}"
                assert not hdrs.get("cookie"), f"Cookie leaked: {hdrs}"
        except (ValueError, KeyError):
            pass

    status, _, _ = request(
        base_url,
        "POST",
        "/otlp/v1/traces",
        body=b"{}",
        headers={"Content-Type": "application/json; charset=utf-8", "Origin": origin},
    )
    assert status == 200, f"valid JSON POST failed: {status}"

    # Valid same-origin Referer without Origin
    status, _, _ = request(
        base_url,
        "POST",
        "/otlp/v1/traces",
        body=b"{}",
        headers={"Content-Type": "application/json", "Referer": f"{origin}/documents"},
    )
    assert status == 200, f"valid same-origin Referer POST failed: {status}"
    print("PASS: legitimate same-origin POSTs (protobuf, json, referer) accepted")

    # 2. Disallowed sub-paths under /otlp/ -> 404
    for bad_path in (
        "/otlp/",
        "/otlp/v1/",
        "/otlp/v1/traces/extra",
        "/otlp/v2/traces",
        "/otlp/admin",
    ):
        status, _, _ = request(
            base_url, "POST", bad_path, body=b"{}", headers=valid_headers
        )
        assert status == 404, f"expected 404 for {bad_path}, got {status}"
    print("PASS: non-exact /otlp/* paths return 404")

    # 3. Non-POST methods -> 405
    for method in ("GET", "PUT", "DELETE", "PATCH", "OPTIONS"):
        status, _, _ = request(
            base_url, method, "/otlp/v1/traces", headers=valid_headers
        )
        assert status == 405, f"expected 405 for {method} /otlp/v1/traces, got {status}"
    print("PASS: non-POST methods return 405")

    # 4. Disallowed Content-Type -> 415
    for bad_ct in ("text/plain", "application/octet-stream", "multipart/form-data", ""):
        hdrs = {"Origin": origin}
        if bad_ct:
            hdrs["Content-Type"] = bad_ct
        status, _, _ = request(
            base_url, "POST", "/otlp/v1/traces", body=b"{}", headers=hdrs
        )
        assert status == 415, f"expected 415 for Content-Type={bad_ct!r}, got {status}"
    print("PASS: disallowed Content-Type returns 415")

    # 5. Cross-origin / missing Origin+Referer -> 403
    for desc, hdrs in [
        ("evil Origin", {"Content-Type": "application/json", "Origin": "https://evil.example"}),
        ("null Origin", {"Content-Type": "application/json", "Origin": "null"}),
        (
            "prefix-spoof Origin",
            {"Content-Type": "application/json", "Origin": f"{origin}.evil.example"},
        ),
        (
            "evil Referer",
            {"Content-Type": "application/json", "Referer": "https://evil.example/page"},
        ),
        ("no Origin or Referer", {"Content-Type": "application/json"}),
    ]:
        status, _, _ = request(base_url, "POST", "/otlp/v1/traces", body=b"{}", headers=hdrs)
        assert status == 403, f"expected 403 for {desc}, got {status}"
    print("PASS: cross-origin and missing Origin/Referer rejected with 403")

    # 6. Oversize payload (> 128 KiB) -> 413
    time.sleep(1.2)  # let rate-limit bucket refill before oversize test
    oversize_body = b"x" * (130 * 1024)
    status, _, _ = request(
        base_url, "POST", "/otlp/v1/traces", body=oversize_body, headers=valid_headers
    )
    assert status == 413, f"expected 413 for 130 KiB payload, got {status}"
    print("PASS: oversize payload (130 KiB > 128 KiB) returns 413")

    # 7. Spoofed X-Otterworks-Browser-App and X-Forwarded-For cannot bypass header or rate limit
    time.sleep(1.2)
    spoof_hdrs = {
        **valid_headers,
        "X-Otterworks-Browser-App": "api-gateway",
        "X-Forwarded-For": "198.51.100.1",
        "Cookie": "session=secret",
    }
    status, data, _ = request(
        base_url, "POST", "/otlp/v1/traces", body=b"{}", headers=spoof_hdrs
    )
    assert status == 200, f"spoof-header probe failed: {status}"
    try:
        echo = json.loads(data)
        if isinstance(echo, dict) and "headers" in echo:
            hdrs = {k.lower(): v for k, v in echo["headers"].items()}
            assert hdrs.get("x-otterworks-browser-app") == expected_app, (
                f"spoofed X-Otterworks-Browser-App not overwritten: {hdrs}"
            )
            assert not hdrs.get("x-forwarded-for"), f"spoofed XFF leaked: {hdrs}"
            assert not hdrs.get("cookie"), f"Cookie leaked: {hdrs}"
    except (ValueError, KeyError):
        pass

    # 8. Burst > 10 requests with varying spoofed X-Forwarded-For -> 429
    def fire(i: int) -> int:
        s, _, _ = request(
            base_url,
            "POST",
            "/otlp/v1/traces",
            body=b"{}",
            headers={**valid_headers, "X-Forwarded-For": f"198.51.100.{(i % 250) + 1}"},
        )
        return s

    with concurrent.futures.ThreadPoolExecutor(max_workers=12) as pool:
        statuses = list(pool.map(fire, range(30)))
    assert 429 in statuses, f"expected 429 during burst (even with rotating XFF), got {statuses}"
    print(f"PASS: burst rate/conn limit triggered 429 ({statuses.count(429)}/30 rejected despite rotating XFF)")


def check_upstream_unavailable(base_url: str) -> None:
    status, _, _ = request(base_url, "GET", "/")
    assert status == 200, f"expected web-app readiness at /, got {status}"
    status, data, _ = request(base_url, "GET", "/otel-config.json")
    assert status == 200, f"expected 200 for /otel-config.json, got {status}"
    assert json.loads(data)["enabled"] is True, "expected browser OTLP to be enabled"
    status, _, _ = request(
        base_url,
        "POST",
        "/otlp/v1/traces",
        body=b"{}",
        headers={"Origin": base_url.rstrip("/"), "Content-Type": "application/json"},
    )
    assert status == 502, f"expected 502 for the unavailable collector, got {status}"
    print("PASS: web-app is ready with OTLP enabled and the collector unavailable")


def check_metrics(base_url: str, metrics_url: str) -> None:
    status, data, headers = request(metrics_url, "GET", "/metrics")
    assert status == 200, f"expected 200 from the exporter, got {status}"
    assert headers.get("content-type", "").startswith("text/plain"), headers
    assert b"nginx_up 1" in data.splitlines(), "exporter could not reach nginx"
    assert b"# TYPE nginx_http_requests_total counter" in data.splitlines(), data

    _, data, _ = request(base_url, "GET", "/stub_status")
    assert b"Active connections:" not in data, "stub_status exposed on the app port"
    print("PASS: exporter serves nginx metrics; stub status is not on the app port")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", required=True)
    parser.add_argument("--metrics-url")
    parser.add_argument("--expected-app", default="web-app")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--expect-disabled", action="store_true")
    mode.add_argument("--expect-upstream-unavailable", action="store_true")
    args = parser.parse_args()

    if args.expect_disabled:
        check_disabled(args.url)
    elif args.expect_upstream_unavailable:
        check_upstream_unavailable(args.url)
    else:
        check_enabled(args.url, args.expected_app)
    if args.metrics_url:
        check_metrics(args.url, args.metrics_url)
    return 0


if __name__ == "__main__":
    sys.exit(main())
