from __future__ import annotations

import argparse
import json
import zlib
from collections import Counter
from contextlib import closing
from datetime import datetime, timezone
from html import escape
from http.client import HTTPConnection, HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from string import Template

HARNESS = Path(__file__).resolve().parent
REPORT = HARNESS.parent / "reports" / "parity.json"


def get_json(port: int, path: str):
    with closing(HTTPConnection("127.0.0.1", port, timeout=2)) as connection:
        connection.request("GET", path)
        with connection.getresponse() as response:
            if response.status != 200:
                raise OSError(f"Unexpected HTTP status: {response.status}")
            return json.load(response)


def service_snapshot(port: int, endpoint: str) -> tuple[bool, list | None]:
    try:
        health = get_json(port, "/health")
        healthy = health["status"] in ("UP", "healthy")
    except (OSError, HTTPException, ValueError, KeyError, TypeError):
        healthy = False
    try:
        plans = get_json(port, endpoint)
        if not isinstance(plans, list):
            raise ValueError("expected a list of plans")
        catalog = sorted(
            [(row["code"], row["tier"], row["monthly_fee"], row["included_units"]) for row in plans],
            key=lambda row: row[0],
        )
    except (OSError, HTTPException, ValueError, KeyError, TypeError):
        catalog = None
    return healthy, catalog


def catalog_status(legacy: list | None, modern: list | None) -> tuple[str, str]:
    if legacy is None or modern is None:
        return "neutral", "Live comparison unavailable"
    if legacy != modern:
        return "bad", "Live plan catalogs differ"
    return "good", f"Live catalog match · {len(legacy)} plans"


def render_service(title, stack, port, endpoint, app_path, healthy, catalog):
    if catalog:
        rows = "".join(
            "<tr>" + "".join(f"<td>{escape(str(cell))}</td>" for cell in (code, tier, f"${fee}", units)) + "</tr>"
            for code, tier, fee, units in catalog
        )
        plans = (
            "<table><thead><tr><th>Plan</th><th>Tier</th><th>Monthly fee</th>"
            f"<th>Included units</th></tr></thead><tbody>{rows}</tbody></table>"
        )
    else:
        plans = "<p>Plan response unavailable.</p>" if catalog is None else "<p>No active plans returned.</p>"
    service_url = f"http://127.0.0.1:{port}"
    return (
        '<article class="card">'
        f'<div class="row"><h2>{title}</h2><span class="pill {"good" if healthy else "bad"}">'
        f'{"Healthy" if healthy else "Health check failed"}</span></div>'
        f'<p>{stack}</p><a href="{service_url}{endpoint}"><code>GET {endpoint}</code></a>'
        f'{plans}<a href="{service_url}{app_path}">Open {title} ↗</a></article>'
    )


def render_report(path: Path) -> str:
    try:
        report = json.loads(path.read_text())
        timestamp = format_time(path.stat().st_mtime)
        results = report["results"]
        counts = Counter(item["status"] for item in results)
        modules = Counter((item["module"], item["status"]) for item in results)
        errors = report["contract_errors"]
    except (OSError, ValueError, KeyError, TypeError):
        return "<p>No readable replay report. Run <code>make procs-parity NS=dev</code> and refresh.</p>"
    summary = " ".join(
        f'<span class="pill {style}">{counts[status]} {status}</span>'
        for status, style in (("PASS", "good"), ("FAIL", "bad" if counts["FAIL"] else "neutral"), ("SKIP", "neutral"))
    )
    coverage = " · ".join(
        f"{count} {escape(module)} {escape(status.lower())}" for (module, status), count in sorted(modules.items())
    )
    return (
        f'<div class="stats">{summary}</div><p>{coverage}</p>'
        '<p>Skipped scenarios belong to modules not yet extracted; they are not passes.</p>'
        f'<p>Saved {timestamp} · {len(errors)} contract errors · <a href="/parity.json">Scenario details ↗</a></p>'
    )


def format_time(timestamp: float) -> str:
    return datetime.fromtimestamp(timestamp, timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


def render_page(legacy_port: int, modern_port: int) -> bytes:
    legacy_health, legacy = service_snapshot(legacy_port, "/plans")
    modern_health, modern = service_snapshot(modern_port, "/api/plans")
    style, status = catalog_status(legacy, modern)
    return Template((HARNESS / "demo.html").read_text()).substitute(
        catalog_status=f'<span class="pill {style}">{status}</span>',
        legacy=render_service(
            "Legacy Billing", "Flask · PostgreSQL stored procedures", legacy_port, "/plans", "/", legacy_health, legacy,
        ),
        modern=render_service(
            "Extracted Billing", "FastAPI · separate PostgreSQL database", modern_port,
            "/api/plans", "/docs", modern_health, modern,
        ),
        checked=format_time(datetime.now(timezone.utc).timestamp()),
        report=render_report(REPORT),
    ).encode()


def main() -> None:
    parser = argparse.ArgumentParser(description="Serve the read-only billing parity demo.")
    parser.add_argument("--namespace", default="dev", help="Namespace passed to make procs-up")
    parser.add_argument("--port", type=int, default=8098)
    args = parser.parse_args()
    offset = zlib.crc32(args.namespace.encode()) % 1000
    legacy_port = 8096 + offset
    modern_port = 12096 + offset

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/":
                body, content_type = render_page(legacy_port, modern_port), "text/html; charset=utf-8"
            elif self.path == "/parity.json":
                try:
                    body, content_type = REPORT.read_bytes(), "application/json"
                except OSError:
                    self.send_error(404, "Replay report not found")
                    return
            else:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

    with ThreadingHTTPServer(("127.0.0.1", args.port), Handler) as server:
        print(f"Billing parity demo: http://127.0.0.1:{args.port}/", flush=True)
        server.serve_forever()


if __name__ == "__main__":
    main()
