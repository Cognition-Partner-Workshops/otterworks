#!/usr/bin/env python3
"""Build observability/migration/parity-manifest.yaml from the four inventories.

One row per alert, recording rule, dashboard panel, saved log query and trace view.
Targets are left empty for phase 4; phase 5 fills `status` and `evidence`.

    python3 observability/migration/build_parity_manifest.py          # write
    python3 observability/migration/build_parity_manifest.py --check  # exit 1 if stale
"""

import argparse
import hashlib
import json
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
INVENTORY = HERE / "inventory"
OUTPUT = HERE / "parity-manifest.yaml"
CATALOG = ROOT / "platform/delivery/services.json"
INPUTS = {
    "alerts": INVENTORY / "alerts.yaml",
    "dashboards": INVENTORY / "dashboards.yaml",
    "logs": INVENTORY / "logs.yaml",
    "producers": INVENTORY / "producers.yaml",
}

# Alert scopes whose rules evaluate (or will evaluate) otterworks-clickhouse series.
TENANT_SCOPES = {"selects-tenant", "selects-tenant-when-emitted"}
AGENT_JOB = 'job="loki.source.kubernetes.pods"'
OVERLAP_WINDOW = "2026-12-10T19:40Z..2026-12-10T20:20Z"

SOAK = {
    "decision": "d-parity-bar",
    "method": "hosted-replay",
    "duration": "5m",
    "per": "batch",
    "driver": "scripts/replay-observability-baseline.py --seconds 300",
    "note": "Each phase-5 batch replays 5 minutes of traffic against the hosted tenant and compares "
            "legacy and target over that window (demo bar).",
}

METHODS = {
    "fires-together": {
        "applies_to": ["alert"],
        "pass": "Over the soak window the legacy rule and its target fire for the same label set "
                "(namespace, service, alertname) within one evaluation interval plus `for`, and neither "
                "fires alone. A rule that fires on neither side passes only if its expression "
                "returns the same (empty) result on both.",
        "routing": "Routing is recorded, not a filter: alerts that reach the 'null' receiver "
                   "count exactly like paging ones.",
    },
    "value-tolerance": {
        "applies_to": ["recording_rule", "dashboard_panel"],
        "pass": "Each series (matched on its grouping labels) differs from legacy by at most "
                "max(relative * |legacy|, absolute) at every step of the soak window.",
        "default_tolerance": {"relative": 0.05, "absolute": 0.0, "step": "30s"},
    },
    "result-set-match": {
        "applies_to": ["log_query", "dashboard_panel", "trace_view"],
        "pass": "Same set of rows over the soak window: log lines keyed by (service_name, "
                "timestamp, line); metric queries by series and value; traces by trace_id and span count.",
        "group_by": "service_name / k8s_container_name, never pod (pod names change on rollout)",
        "log_verifier": "scripts/log-event-parity.sh (observability/migration/log_event_parity.py): "
                        "per-event Loki vs ClickHouse Alloy dual-write on count_over_time-aligned buckets",
    },
    "content-match": {
        "applies_to": ["dashboard_panel"],
        "pass": "Text panels: same content, with each link rewritten to a ClickStack view that resolves.",
    },
}

STATUSES = {
    "pending-target": "Parity required; target not defined yet (phase 4).",
    "target-defined": "Target filled in; not proven yet.",
    "proven": "Phase 5 evidence recorded and passing.",
    "failed": "Phase 5 evidence recorded and failing.",
    "not-required": "Kept for completeness; never evaluates this tenant (see parity.reason).",
}

EMPTY_TARGET = {"phase": 4, "clickhouse_sql": None, "materialized_view": None, "clickstack_object": None}


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load(path):
    return yaml.safe_load(path.read_text())


def row(kind, rid, name, inventory, ref, owner, legacy, scope, required, method, reason=None, extra=None):
    parity = {"method": method, "required": required}
    if extra:
        parity.update(extra)
    if reason:
        parity["reason"] = reason
    return {
        "id": rid,
        "kind": kind,
        "name": name,
        "inventory": {"file": inventory, "ref": ref},
        "owner": owner,
        "legacy": legacy,
        "tenant_scope": scope,
        "target": dict(EMPTY_TARGET),
        "parity": parity,
        "status": "pending-target" if required else "not-required",
        "evidence": None,
    }


def receivers(routing):
    if "routes" in routing:
        return sorted({route["receiver"] for route in routing["routes"]})
    return routing.get("receiver")


def alert_rows(alerts):
    out = []
    for r in alerts["rules"]:
        src = r["source"]
        scope = r["tenant"]["scope"]
        loaded_scope = r["tenant"].get("if_loaded_in_cluster")
        required = scope in TENANT_SCOPES or (scope == "compose-only" and loaded_scope in TENANT_SCOPES)
        reason = None
        if not required:
            reason = r["tenant"].get("reason") or r["tenant"].get("evaluated_by") or scope
        kind = "alert" if r["kind"] == "alert" else "recording_rule"
        legacy = {
            "system": src["system"],
            "query_language": "cloudwatch" if src["system"] == "aws-cloudwatch" else "promql",
            "query": r["expr"],
        }
        if kind == "alert":
            legacy.update({"for": r.get("for"), "severity": r.get("severity")})
        legacy["routing"] = receivers(r["routing"])
        extra = {}
        if scope == "compose-only":
            extra["note"] = (f"Evaluated only by local compose today; would be {loaded_scope} if loaded in "
                             "the shared cluster. Legacy side for parity: run the expression read-only "
                             "against the shared Prometheus query API.")
        out.append(row(
            kind, f"{kind}:{r['id']}", r["name"], "inventory/alerts.yaml", r["id"],
            {"team": r["labels"].get("team"), "services": r["services"],
             "defined_in": src.get("file") or src.get("prometheusrule")},
            legacy, {"scope": scope, "if_loaded_in_cluster": loaded_scope} if loaded_scope else {"scope": scope},
            required, "fires-together" if kind == "alert" else "value-tolerance", reason, extra or None,
        ))
    return out


def log_query_rows(logs):
    out = []
    for dash in logs["queries"]["dashboards"]:
        for p in dash["panels"]:
            rid = f"log_query:{dash['dashboard']['uid']}:{p['id']}"
            extra = {"panel_row": f"dashboard_panel:{dash['dashboard']['uid']}:{p['id']}"}
            if 'dataset="synthetic"' not in p["expr"]:
                extra["dedupe"] = {
                    "why": "logs.yaml gotchas.duplicate_lines_after_agent_switch",
                    "window": OVERLAP_WINDOW,
                    "legacy_filter": AGENT_JOB,
                    "rule": "Over the old-collector overlap count each line once: keep only the agent "
                            f"label set ({AGENT_JOB}) on the legacy side.",
                }
            out.append(row(
                "log_query", rid, p["title"], "inventory/logs.yaml",
                f"queries.dashboards[{dash['dashboard']['uid']}].panels[{p['id']}]",
                {"team": None, "services": ["document-service"] if "synthetic" in p["expr"] else
                 "all deployed in otterworks-clickhouse", "defined_in": dash["source"]},
                {"system": "tenant-loki", "query_language": "logql", "query": p["expr"],
                 "datasource_uid": dash["datasource_uid"], "time_range": dash["dashboard"]["time"]},
                {"scope": "selects-tenant"}, True, "result-set-match", extra=extra,
            ))
    return out


def panel_rows(dashboards, log_ids):
    out = []
    for db in dashboards["dashboards"]:
        for p in db["panels"]:
            rid = f"dashboard_panel:{db['uid']}:{p['id']}"
            log_ref = f"log_query:{db['uid']}:{p['id']}"
            ds = p["datasource"]["type"] if isinstance(p["datasource"], dict) else p["datasource"]
            extra = {}
            if p["type"] == "text":
                method = "content-match"
            elif log_ref in log_ids:
                method = "result-set-match"
                extra["log_query_row"] = log_ref
            else:
                method = "value-tolerance"
            out.append(row(
                "dashboard_panel", rid, f"{db['title']} / {p['title']}", "inventory/dashboards.yaml",
                f"dashboards[{db['uid']}].panels[{p['id']}]",
                {"team": None, "services": p["services_covered"], "defined_in": db["source_file"]},
                {"system": "grafana", "dashboard_uid": db["uid"], "panel_type": p["type"], "datasource": ds,
                 "query": [q.get("expr") for q in p["query"]] or None, "unit": p["unit"],
                 "thresholds": p["thresholds"]},
                {"scope": db["scope"], "tenant_namespace_scoped": p["tenant_namespace_scoped"]},
                True, method, extra=extra or None,
            ))
    return out


def trace_rows(dashboards):
    out = []
    for t in dashboards["trace_views"]:
        out.append(row(
            "trace_view", f"trace_view:{t['id']}", t["title"], "inventory/dashboards.yaml",
            f"trace_views[{t['id']}]",
            {"team": None,
             "services": t.get("services_covered") or t.get("services_linked_in_legacy_panel", []),
             "defined_in": t.get("source_file")},
            {"system": t["tool"], "query": t.get("url_shared_cluster") or t.get("url_pattern_shared_cluster"),
             "filters": t.get("filters")},
            {"scope": t["scope"]}, True, "result-set-match",
        ))
    return out


def gaps(producers):
    return [{"id": g["id"], "severity": g["severity"], "status": g.get("status", "open"), "summary": g["summary"]}
            for g in producers["gaps"]]


def build():
    alerts, dashboards, logs, producers = (load(INPUTS[k]) for k in ("alerts", "dashboards", "logs", "producers"))
    catalog = json.loads(CATALOG.read_text())
    logs_rows = log_query_rows(logs)
    rows = (alert_rows(alerts) + panel_rows(dashboards, {r["id"] for r in logs_rows})
            + logs_rows + trace_rows(dashboards))

    def count(pred):
        return sum(1 for r in rows if pred(r))

    teams = count(lambda r: r["owner"]["team"])
    kinds = ["alert", "recording_rule", "dashboard_panel", "log_query", "trace_view"]
    summary = {
        "rows": len(rows),
        "by_kind": {k: {"total": count(lambda r, k=k: r["kind"] == k),
                        "parity_required": count(lambda r, k=k: r["kind"] == k and r["parity"]["required"])}
                    for k in kinds},
        "by_status": {s: count(lambda r, s=s: r["status"] == s) for s in STATUSES if count(lambda r, s=s: r["status"] == s)},
        "null_routed_alerts_required": count(
            lambda r: r["kind"] == "alert" and r["parity"]["required"] and "null" in (r["legacy"]["routing"] or [])),
        "rows_without_owner_team": count(lambda r: not r["owner"]["team"]),
    }
    return {
        "apiVersion": "otterworks.io/migration-parity/v1",
        "kind": "ParityManifest",
        "tenant": "clickhouse",
        "namespace": "otterworks-clickhouse",
        "plan_step": "s1.5",
        "generator": "observability/migration/build_parity_manifest.py",
        "inputs": {k: {"file": str(p.relative_to(ROOT)), "sha256": sha256(p)} for k, p in INPUTS.items()},
        "catalog": {"file": str(CATALOG.relative_to(ROOT)), "services": [s["name"] for s in catalog],
                    "deployed_in_tenant": [s["name"] for s in catalog if s.get("core")]},
        "completeness": {
            "rule": "Every alert, recording rule, dashboard panel, saved log query and trace view in the "
                    "inventories has exactly one row here; 'not a single alert or dashboard lost' means every "
                    "row with parity.required=true reaches status 'proven'.",
            "dashboards": "Shared Grafana read-only check by the human (2026-12-10): the Legacy dashboard "
                          "(ow-observability-baseline) is the only tenant-specific dashboard; the 7 repo "
                          "dashboards are rebuilt as tenant equivalents per dashboards.yaml migration_action.",
            "alerts": "Rows are kept regardless of receiver; alerts that route to 'null' count.",
            "logs": "Loki ruler has no rules; the 3 LogQL panels are the only saved log queries "
                    "(no runbook, tool, skill or alert uses LogQL).",
            "required_rule": "parity.required is true for tenant scopes selects-tenant and "
                             "selects-tenant-when-emitted, for compose-only rules that would select the "
                             "tenant if loaded, and for every dashboard panel, log query and trace view. "
                             "Rows scoped other-tenants-only or not-tenant-signal stay listed as not-required.",
            "owner": f"No source names an owning team except {teams} rule labels (team=sre|otterworks); "
                     "owner.services and owner.defined_in identify who owns each row.",
        },
        "soak": SOAK,
        "parity_methods": METHODS,
        "statuses": STATUSES,
        "summary": summary,
        "producer_gaps": gaps(producers),
        "rows": rows,
    }


def render(doc):
    header = ("# Generated by observability/migration/build_parity_manifest.py from inventory/*.yaml.\n"
              "# Regenerate rather than hand-edit the inventory-derived fields; phases 4 and 5 fill\n"
              "# target, status and evidence.\n")
    return header + yaml.safe_dump(doc, sort_keys=False, width=110, allow_unicode=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    text = render(build())
    if args.check:
        if not OUTPUT.exists() or OUTPUT.read_text() != text:
            print(f"{OUTPUT.relative_to(ROOT)} is stale; rerun {Path(__file__).name}", file=sys.stderr)
            return 1
        return 0
    OUTPUT.write_text(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
