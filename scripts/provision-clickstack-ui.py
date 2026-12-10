#!/usr/bin/env python3
"""Declarative ClickStack UI (HyperDX) provisioning, verification, and export.

Reconciles ClickStack UI webhooks, dashboards, and shadow alerts from JSON files
under ``observability/clickstack/`` via ClickStack's External API v2, verifies
that the Logs, Traces, and Metrics sources read the ClickHouse tables written by
``baseline-log-collector`` with bidirectional ``TraceId`` correlation, and
supports exporting UI state back to PR-reviewable JSON.

Stdlib-only so CI and operator environments need no extra Python packages.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
from pathlib import Path
import sys
import urllib.error
import urllib.request

DEFAULT_CONFIG_DIR = Path(__file__).resolve().parents[1] / "observability" / "clickstack"
DEFAULT_WEBHOOK_URL = "http://alert-webhook-sink:8090/webhook"

EXPECTED_METRIC_TABLES = {
    "gauge": "otel_metrics_gauge",
    "sum": "otel_metrics_sum",
    "histogram": "otel_metrics_histogram",
    "summary": "otel_metrics_summary",
    "exponential histogram": "otel_metrics_exponential_histogram",
}


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class ClickStackClient:
    """Minimal stdlib client for ClickStack UI (HyperDX) auth and External API v2."""

    def __init__(self, base_url: str, api_key: str | None = None, basic_auth: str | None = None):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.basic_auth = basic_auth
        self._no_redirect = urllib.request.build_opener(_NoRedirect())

    def _base_headers(self, use_api_key: bool = True, cookie: str | None = None) -> dict[str, str]:
        headers: dict[str, str] = {"Content-Type": "application/json"}
        if self.basic_auth and not use_api_key:
            token = base64.b64encode(self.basic_auth.encode()).decode()
            headers["Authorization"] = f"Basic {token}"
        elif use_api_key and self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        if cookie:
            headers["Cookie"] = cookie
        return headers

    def request(
        self,
        method: str,
        path: str,
        body: object | None = None,
        *,
        use_api_key: bool = True,
        cookie: str | None = None,
        follow_redirects: bool = True,
        timeout: int = 20,
    ) -> tuple[int, object, dict[str, list[str]]]:
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(
            self.base_url + path,
            data=data,
            headers=self._base_headers(use_api_key=use_api_key, cookie=cookie),
            method=method,
        )
        opener = urllib.request.build_opener() if follow_redirects else self._no_redirect
        try:
            with opener.open(req, timeout=timeout) as resp:
                raw = resp.read().decode()
                parsed = json.loads(raw) if raw else {}
                headers = {k.lower(): resp.headers.get_all(k) or [] for k in resp.headers.keys()}
                return resp.status, parsed, headers
        except urllib.error.HTTPError as err:
            raw = err.read().decode()
            try:
                parsed = json.loads(raw) if raw else {}
            except json.JSONDecodeError:
                parsed = raw
            headers = {k.lower(): err.headers.get_all(k) or [] for k in err.headers.keys()}
            return err.code, parsed, headers

    def api_v2(self, method: str, subpath: str, body: object | None = None) -> object:
        # Next.js on :8080 proxies /api/<path> -> backend :8000/<path>, so External API v2
        # lives at /api/api/v2/... when hitting the UI port (:8080 or ingress).
        prefix = "/api/api/v2"
        status, payload, _ = self.request(method, prefix + subpath, body=body, use_api_key=True)
        if status == 404:
            # Direct API port (:8000) mounts External API v2 at /api/v2/...
            status, payload, _ = self.request(method, "/api/v2" + subpath, body=body, use_api_key=True)
        if status >= 400:
            raise RuntimeError(f"ClickStack API {method} {subpath} failed ({status}): {payload}")
        return payload

    def ensure_api_key(
        self,
        email: str | None,
        password: str | None,
        bootstrap_if_empty: bool = False,
    ) -> str:
        if self.api_key:
            self.api_v2("GET", "")
            return self.api_key
        if not email or not password:
            raise RuntimeError("Provide --api-key (CLICKSTACK_API_KEY) or --email and --password")

        status, install, _ = self.request("GET", "/api/installation", use_api_key=False)
        if status != 200 or not isinstance(install, dict):
            raise RuntimeError(f"GET /api/installation failed ({status}): {install}")

        if not install.get("isTeamExisting"):
            if not bootstrap_if_empty:
                raise RuntimeError(
                    "ClickStack has no initialized team yet; pass --bootstrap-if-empty "
                    "with --email/--password to create the initial team and default sources."
                )
            reg_status, reg_body, _ = self.request(
                "POST",
                "/api/register/password",
                body={"email": email, "password": password, "confirmPassword": password},
                use_api_key=False,
                follow_redirects=False,
            )
            if reg_status not in (200, 201, 302, 303):
                raise RuntimeError(f"POST /api/register/password failed ({reg_status}): {reg_body}")

        login_status, login_body, headers = self.request(
            "POST",
            "/api/login/password",
            body={"email": email, "password": password},
            use_api_key=False,
            follow_redirects=False,
        )
        if login_status not in (200, 302, 303):
            raise RuntimeError(f"POST /api/login/password failed ({login_status}): {login_body}")
        cookies = headers.get("set-cookie", [])
        cookie_header = "; ".join(c.split(";", 1)[0] for c in cookies)
        if not cookie_header:
            raise RuntimeError("Login succeeded without returning a session cookie")

        me_status, me_body, _ = self.request("GET", "/api/me", use_api_key=False, cookie=cookie_header)
        if me_status != 200 or not isinstance(me_body, dict) or not me_body.get("accessKey"):
            raise RuntimeError(f"GET /api/me failed ({me_status}): {me_body}")
        self.api_key = me_body["accessKey"]
        return self.api_key


def verify_sources_and_correlation(client: ClickStackClient) -> dict[str, dict]:
    """Assert Local ClickHouse connection, OTel tables, and bidirectional TraceId correlation."""
    conns = client.api_v2("GET", "/connections")["data"]
    if not conns:
        raise RuntimeError("No ClickHouse connections configured in ClickStack UI")

    sources_list = client.api_v2("GET", "/sources")["data"]
    by_name = {s["name"]: s for s in sources_list}
    for required in ("Logs", "Traces", "Metrics"):
        if required not in by_name:
            raise RuntimeError(f"Missing required ClickStack source {required!r}; found {sorted(by_name)}")

    logs, traces, metrics = by_name["Logs"], by_name["Traces"], by_name["Metrics"]

    if logs.get("from") != {"databaseName": "default", "tableName": "otel_logs"}:
        raise RuntimeError(f"Logs source points to unexpected table: {logs.get('from')}")
    if traces.get("from") != {"databaseName": "default", "tableName": "otel_traces"}:
        raise RuntimeError(f"Traces source points to unexpected table: {traces.get('from')}")
    if metrics.get("from", {}).get("databaseName") != "default":
        raise RuntimeError(f"Metrics source points to unexpected database: {metrics.get('from')}")

    metric_tables = metrics.get("metricTables") or {}
    for kind, expected_table in EXPECTED_METRIC_TABLES.items():
        if metric_tables.get(kind) != expected_table:
            raise RuntimeError(
                f"Metrics source missing {kind!r} -> {expected_table!r}: got {metric_tables}"
            )

    if logs.get("traceIdExpression") != "TraceId" or traces.get("traceIdExpression") != "TraceId":
        raise RuntimeError("Logs and Traces sources must correlate via traceIdExpression='TraceId'")
    if logs.get("traceSourceId") != traces.get("id"):
        raise RuntimeError(
            f"Logs.traceSourceId ({logs.get('traceSourceId')}) != Traces.id ({traces.get('id')})"
        )
    if traces.get("logSourceId") != logs.get("id"):
        raise RuntimeError(
            f"Traces.logSourceId ({traces.get('logSourceId')}) != Logs.id ({logs.get('id')})"
        )
    if metrics.get("logSourceId") != logs.get("id"):
        raise RuntimeError(
            f"Metrics.logSourceId ({metrics.get('logSourceId')}) != Logs.id ({logs.get('id')})"
        )

    return by_name


def resolve_placeholders(
    obj: object,
    *,
    sources_by_name: dict[str, dict],
    dashboards_by_name: dict[str, dict],
    webhooks_by_name: dict[str, dict],
    webhook_url: str,
) -> object:
    """Resolve symbolic references ($source:, $dashboard:, $tile:, $webhook:, ${ALERT_WEBHOOK_URL})."""
    if isinstance(obj, dict):
        return {
            k: resolve_placeholders(
                v,
                sources_by_name=sources_by_name,
                dashboards_by_name=dashboards_by_name,
                webhooks_by_name=webhooks_by_name,
                webhook_url=webhook_url,
            )
            for k, v in obj.items()
        }
    if isinstance(obj, list):
        return [
            resolve_placeholders(
                v,
                sources_by_name=sources_by_name,
                dashboards_by_name=dashboards_by_name,
                webhooks_by_name=webhooks_by_name,
                webhook_url=webhook_url,
            )
            for v in obj
        ]
    if not isinstance(obj, str):
        return obj

    if "${ALERT_WEBHOOK_URL}" in obj:
        return obj.replace("${ALERT_WEBHOOK_URL}", webhook_url)
    if obj.startswith("$source:"):
        name = obj.split(":", 1)[1]
        if name not in sources_by_name:
            raise KeyError(f"Unknown source placeholder {obj!r}")
        return sources_by_name[name]["id"]
    if obj.startswith("$webhook:"):
        name = obj.split(":", 1)[1]
        if name not in webhooks_by_name:
            raise KeyError(f"Unknown webhook placeholder {obj!r}")
        return webhooks_by_name[name]["id"]
    if obj.startswith("$dashboard:"):
        name = obj.split(":", 1)[1]
        if name not in dashboards_by_name:
            raise KeyError(f"Unknown dashboard placeholder {obj!r}")
        return dashboards_by_name[name]["id"]
    if obj.startswith("$tile:"):
        parts = obj.split(":", 2)
        if len(parts) != 3:
            raise KeyError(f"Malformed tile placeholder {obj!r}; expected $tile:<dashboard>:<tile>")
        dash_name, tile_name = parts[1], parts[2]
        dash = dashboards_by_name.get(dash_name)
        if not dash:
            raise KeyError(f"Unknown dashboard in tile placeholder {obj!r}")
        for tile in dash.get("tiles", []):
            if tile.get("name") == tile_name:
                return tile["id"]
        raise KeyError(f"Unknown tile {tile_name!r} in dashboard {dash_name!r}")
    return obj


def _load_json_specs(directory: Path) -> list[dict]:
    specs: list[dict] = []
    if not directory.is_dir():
        return specs
    for path in sorted(directory.glob("*.json")):
        data = json.loads(path.read_text())
        if isinstance(data, list):
            specs.extend(data)
        elif isinstance(data, dict):
            specs.append(data)
        else:
            raise ValueError(f"{path} must contain a JSON object or array")
    return specs


def provision(client: ClickStackClient, config_dir: Path, webhook_url: str) -> dict:
    sources_by_name = verify_sources_and_correlation(client)

    # 1. Reconcile webhooks
    existing_webhooks = {w["name"]: w for w in client.api_v2("GET", "/webhooks")["data"]}
    webhooks_by_name = dict(existing_webhooks)
    for raw_spec in _load_json_specs(config_dir / "webhooks"):
        spec = resolve_placeholders(
            raw_spec,
            sources_by_name=sources_by_name,
            dashboards_by_name={},
            webhooks_by_name=webhooks_by_name,
            webhook_url=webhook_url,
        )
        client.api_v2("POST", "/webhooks/validate", body=spec)
        name = spec["name"]
        if name in existing_webhooks:
            updated = client.api_v2("PUT", f"/webhooks/{existing_webhooks[name]['id']}", body=spec)["data"]
            webhooks_by_name[name] = updated
        else:
            created = client.api_v2("POST", "/webhooks", body=spec)["data"]
            webhooks_by_name[name] = created

    # 2. Reconcile dashboards
    existing_dashboards = {d["name"]: d for d in client.api_v2("GET", "/dashboards")["data"]}
    dashboards_by_name = dict(existing_dashboards)
    for raw_spec in _load_json_specs(config_dir / "dashboards"):
        spec = resolve_placeholders(
            raw_spec,
            sources_by_name=sources_by_name,
            dashboards_by_name=dashboards_by_name,
            webhooks_by_name=webhooks_by_name,
            webhook_url=webhook_url,
        )
        name = spec["name"]
        if name in existing_dashboards:
            # Preserve existing tile IDs by tile name so tile-bound alerts remain attached.
            prev_tiles = {t["name"]: t["id"] for t in existing_dashboards[name].get("tiles", []) if t.get("id")}
            for tile in spec.get("tiles", []):
                if tile.get("name") in prev_tiles:
                    tile["id"] = prev_tiles[tile["name"]]
            client.api_v2("POST", "/dashboards/validate", body=spec)
            updated = client.api_v2("PUT", f"/dashboards/{existing_dashboards[name]['id']}", body=spec)["data"]
            dashboards_by_name[name] = updated
        else:
            client.api_v2("POST", "/dashboards/validate", body=spec)
            created = client.api_v2("POST", "/dashboards", body=spec)["data"]
            dashboards_by_name[name] = created

    # 3. Reconcile alerts
    existing_alerts = {a.get("name"): a for a in client.api_v2("GET", "/alerts")["data"] if a.get("name")}
    alerts_by_name = dict(existing_alerts)
    for raw_spec in _load_json_specs(config_dir / "alerts"):
        spec = resolve_placeholders(
            raw_spec,
            sources_by_name=sources_by_name,
            dashboards_by_name=dashboards_by_name,
            webhooks_by_name=webhooks_by_name,
            webhook_url=webhook_url,
        )
        name = spec["name"]
        if name in existing_alerts:
            updated = client.api_v2("PUT", f"/alerts/{existing_alerts[name]['id']}", body=spec)["data"]
            alerts_by_name[name] = updated
        else:
            created = client.api_v2("POST", "/alerts", body=spec)["data"]
            alerts_by_name[name] = created

    return {
        "sources": sorted(sources_by_name),
        "webhooks": {k: v["id"] for k, v in webhooks_by_name.items()},
        "dashboards": {k: v["id"] for k, v in dashboards_by_name.items()},
        "alerts": {k: v["id"] for k, v in alerts_by_name.items()},
    }


def export_state(client: ClickStackClient) -> dict:
    """Export ClickStack UI configuration with ObjectIds normalized to portable placeholders."""
    sources = client.api_v2("GET", "/sources")["data"]
    webhooks = client.api_v2("GET", "/webhooks")["data"]
    dashboards = client.api_v2("GET", "/dashboards")["data"]
    alerts = client.api_v2("GET", "/alerts")["data"]

    source_id_to_name = {s["id"]: s["name"] for s in sources}
    webhook_id_to_name = {w["id"]: w["name"] for w in webhooks}
    dashboard_id_to_name = {d["id"]: d["name"] for d in dashboards}
    tile_id_to_ref = {
        t["id"]: f"$tile:{d['name']}:{t['name']}"
        for d in dashboards
        for t in d.get("tiles", [])
        if t.get("id")
    }

    def normalize(obj: object) -> object:
        if isinstance(obj, dict):
            out = {}
            for k, v in obj.items():
                if k in ("id", "_id", "createdAt", "updatedAt", "createdBy", "team", "state"):
                    continue
                if k == "sourceId" and v in source_id_to_name:
                    out[k] = f"$source:{source_id_to_name[v]}"
                elif k == "webhookId" and v in webhook_id_to_name:
                    out[k] = f"$webhook:{webhook_id_to_name[v]}"
                elif k == "dashboardId" and v in dashboard_id_to_name:
                    out[k] = f"$dashboard:{dashboard_id_to_name[v]}"
                elif k == "tileId" and v in tile_id_to_ref:
                    out[k] = tile_id_to_ref[v]
                else:
                    out[k] = normalize(v)
            return out
        if isinstance(obj, list):
            return [normalize(v) for v in obj]
        return obj

    return {
        "sources": [
            {
                "name": s["name"],
                "kind": s["kind"],
                "from": s.get("from"),
                "metricTables": s.get("metricTables"),
                "traceIdExpression": s.get("traceIdExpression"),
                "traceSource": source_id_to_name.get(s.get("traceSourceId")),
                "logSource": source_id_to_name.get(s.get("logSourceId")),
                "metricSource": source_id_to_name.get(s.get("metricSourceId")),
            }
            for s in sources
        ],
        "webhooks": [normalize(w) for w in webhooks],
        "dashboards": [normalize(d) for d in dashboards],
        "alerts": [normalize(a) for a in alerts],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Provision, verify, or export ClickStack UI config.")
    parser.add_argument("action", choices=["provision", "verify-sources", "export"])
    parser.add_argument("--url", default=os.environ.get("CLICKSTACK_URL", "http://127.0.0.1:18080"))
    parser.add_argument("--api-key", default=os.environ.get("CLICKSTACK_API_KEY"))
    parser.add_argument("--email", default=os.environ.get("CLICKSTACK_EMAIL"))
    parser.add_argument("--password", default=os.environ.get("CLICKSTACK_PASSWORD"))
    parser.add_argument("--basic-auth", default=os.environ.get("CLICKSTACK_BASIC_AUTH"))
    parser.add_argument("--bootstrap-if-empty", action="store_true")
    parser.add_argument("--config-dir", type=Path, default=DEFAULT_CONFIG_DIR)
    parser.add_argument(
        "--webhook-url",
        default=os.environ.get("ALERT_WEBHOOK_URL", DEFAULT_WEBHOOK_URL),
    )
    parser.add_argument("--output", type=Path, help="Optional output file for export action")
    args = parser.parse_args()

    client = ClickStackClient(args.url, api_key=args.api_key, basic_auth=args.basic_auth)
    client.ensure_api_key(args.email, args.password, bootstrap_if_empty=args.bootstrap_if_empty)

    if args.action == "verify-sources":
        sources = verify_sources_and_correlation(client)
        print(json.dumps({"status": "ok", "sources": sorted(sources)}, indent=2))
        return 0

    if args.action == "provision":
        result = provision(client, args.config_dir, args.webhook_url)
        print(json.dumps({"status": "ok", **result}, indent=2))
        return 0

    exported = export_state(client)
    rendered = json.dumps(exported, indent=2) + "\n"
    if args.output:
        args.output.write_text(rendered)
        print(f"Exported ClickStack UI config to {args.output}")
    else:
        print(rendered, end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
