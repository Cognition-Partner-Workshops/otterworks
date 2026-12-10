#!/usr/bin/env python3
"""Builds alerts.yaml: every alerting/recording rule that can evaluate signals of the
delivery-catalog services in the tenant namespace, with its routing.

Git sources are parsed from this checkout. Live sources come from a directory of
read-only dumps taken from the shared cluster (see README.md for the commands);
nothing here writes to the cluster.

    python3 observability/migration/inventory/build_alerts.py --live <dump-dir>
"""
import argparse
import datetime as dt
import json
import re
from pathlib import Path

import promql_parser as pp
import yaml

ROOT = Path(__file__).resolve().parents[3]
OUT = Path(__file__).resolve().parent / "alerts.yaml"
TENANT = "clickhouse"
NAMESPACE = f"otterworks-{TENANT}"
# Namespaces the inventory may name. Any other otterworks-* namespace found in a
# live route is written as otterworks-<other-tenant>.
NAMED_NAMESPACES = {
    NAMESPACE, "otterworks-main", "otterworks-incident", "otterworks-odl",
    "otterworks-oncall", "otterworks-cloud-worker", "monitoring", "kube-system",
}
LINK_KEYS = ("runbook_url", "dashboard_url", "traces_url", "logs_url", "link")

GIT_PROM_FILES = [
    ("compose-prometheus", "observability/prometheus/alerts.yml"),
    ("compose-prometheus", "observability/prometheus/recording_rules.yml"),
    ("compose-prometheus", "observability/prometheus/incident_alerts.yml"),
    ("document-service-chart", "infrastructure/helm/document-service/files/incident_alerts.yml"),
    ("oncall-prometheusrule", "incident/oncall/prometheus.yaml"),
]
SERVICE_PREFIXES = {
    "api_gateway_": "api-gateway", "auth_": "auth-service", "file_": "file-service",
    "document_": "document-service", "otterworks_document": "document-service",
    "otterworks_request_log": "document-service", "otterworks_stats": "document-service",
    "collab_": "collab-service", "notification": "notification-service",
    "search_": "search-service", "analytics_": "analytics-service",
    "admin_": "admin-service", "audit_": "audit-service", "report_": "report-service",
}
SERVICE_LABELS = ("job", "service", "container", "app", "deployment", "pod",
                  "app_kubernetes_io_name", "exported_service", "affected_service")
WORKLOAD_PREFIXES = ("kube_pod", "kube_deployment", "kube_statefulset", "kube_daemonset", "kube_job",
                     "kube_cronjob", "kube_horizontalpodautoscaler", "kube_persistentvolumeclaim",
                     "kube_poddisruptionbudget", "kube_resourcequota", "kube_replicaset", "container_",
                     "kubelet_volume_stats", "namespace_", "node_namespace_pod", "cluster:namespace:")


# ---------------------------------------------------------------- PromQL analysis
def selectors(node, out=None):
    out = [] if out is None else out
    name = type(node).__name__
    if name == "VectorSelector":
        out.append(node)
        return out
    for attr in ("lhs", "rhs", "expr", "param", "vector_selector"):
        child = getattr(node, attr, None)
        if child is not None and not isinstance(child, (str, int, float)):
            selectors(child, out)
    for child in getattr(node, "args", None) or []:
        selectors(child, out)
    return out


def parse(expr):
    try:
        return pp.parse(expr)
    except Exception:  # noqa: BLE001 - non-PromQL (Grafana math) or template text
        return None


def selector_name(vs):
    if vs.name:
        return vs.name
    for m in vs.matchers.matchers:
        if m.name == "__name__":
            return m.value
    return None


def matches(op, value, candidate):
    op = str(op).split(".")[-1]
    if op == "Equal":
        return candidate == value
    if op == "NotEqual":
        return candidate != value
    if op == "Re":
        return re.fullmatch(value, candidate) is not None
    return re.fullmatch(value, candidate) is None


def label_admits(vs, label, candidate):
    """None when the selector has no matcher on label, else whether candidate passes."""
    ms = [m for m in vs.matchers.matchers if m.name == label]
    if not ms:
        return None
    return all(matches(m.op, m.value, candidate) for m in ms)


def pinned_namespaces(vs):
    return sorted({m.value for m in vs.matchers.matchers
                   if m.name in ("namespace", "exported_namespace")
                   and str(m.op).endswith("Equal") and not str(m.op).endswith("NotEqual")})


def keeps_label(node, label):
    name = type(node).__name__
    if node is None:
        return False
    if name in ("VectorSelector", "MatrixSelector"):
        return True
    if name in ("NumberLiteral", "StringLiteral"):
        return False
    if name in ("ParenExpr", "UnaryExpr", "SubqueryExpr"):
        return keeps_label(node.expr, label)
    if name == "AggregateExpr":
        mod = node.modifier
        if mod is None:
            return False
        has = label in list(mod.labels)
        return has if str(mod.type).endswith("By") else not has
    if name == "Call":
        fn = node.func.name
        if fn in ("time", "vector", "scalar"):
            return False
        if fn in ("absent", "absent_over_time"):
            return any(m.name == label for vs in selectors(node) for m in vs.matchers.matchers)
        if fn == "label_replace" and len(node.args) > 1:
            return True
        args = [a for a in node.args if type(a).__name__ not in ("NumberLiteral", "StringLiteral")]
        return keeps_label(args[-1] if fn == "histogram_quantile" else args[0], label) if args else False
    if name == "BinaryExpr":
        lhs_scalar = type(node.lhs).__name__ == "NumberLiteral"
        rhs_scalar = type(node.rhs).__name__ == "NumberLiteral"
        if lhs_scalar:
            return keeps_label(node.rhs, label)
        if rhs_scalar:
            return keeps_label(node.lhs, label)
        mod = node.modifier
        if mod is not None and mod.matching is not None and str(mod.card).endswith("OneToOne"):
            labels = list(mod.matching.labels)
            if str(mod.matching.type).endswith("On"):
                return label in labels
            if label in labels:
                return False
        if str(node.op) in ("or",):
            return keeps_label(node.lhs, label) or keeps_label(node.rhs, label)
        return keeps_label(node.lhs, label)
    return False


# ---------------------------------------------------------------- context
class Context:
    def __init__(self, live):
        self.catalog = json.loads((ROOT / "platform/delivery/services.json").read_text())
        self.names = [s["name"] for s in self.catalog]
        self.core = [s["name"] for s in self.catalog if s.get("core")]
        self.live = live
        self.tenant_series = {}  # metric -> set(job)
        self.ow_series = {}      # metric -> set(job) across otterworks-* namespaces
        self.namespaced = set()
        self.deployed = set()
        self.monitored = set()
        self.rec_capable = {}   # recording-rule output -> keeps tenant series
        self.rec_services = {}  # recording-rule output -> services it evaluates
        if live:
            for r in self._vector("tenant-metrics.json"):
                self.tenant_series.setdefault(r["__name__"], set()).add(r.get("job", ""))
            for r in self._vector("ow-metrics.json"):
                self.ow_series.setdefault(r["__name__"], set()).add(r.get("job", ""))
            self.namespaced = {r["__name__"] for r in self._vector("ns-metrics.json")}
            for line in (live / "ch-pods.txt").read_text().splitlines()[1:]:
                parts = line.split()
                if parts and parts[0] in self.names:
                    self.deployed.add(parts[0])
            for line in (live / "monitors.txt").read_text().splitlines():
                parts = line.split()
                if len(parts) > 1 and parts[0] == NAMESPACE:
                    self.monitored.add(parts[1].split("/")[-1])

    def _vector(self, fname):
        return [r["metric"] for r in json.loads((self.live / fname).read_text())["data"]["result"]]

    def workload_metric(self, metric):
        """kube-state-metrics/cAdvisor series that carry the namespace of a tenant workload."""
        if not metric.startswith(WORKLOAD_PREFIXES):
            return False
        return metric in self.namespaced or metric in self.ow_series or ":" in metric

    def services_for(self, vs, metric):
        if self.workload_metric(metric):
            return ["all-workloads"]
        if metric in self.rec_services:
            return sorted(self.rec_services[metric])
        positive = [m for m in vs.matchers.matchers
                    if m.name in SERVICE_LABELS and str(m.op).split(".")[-1] in ("Equal", "Re")]
        if positive:
            labels = {m.name for m in positive}
            return [n for n in self.names
                    if all(label_admits(vs, lbl, n) or label_admits(vs, lbl, f"{n}-0-a") for lbl in labels)]
        jobs = self.ow_series.get(metric, set()) | self.tenant_series.get(metric, set())
        hits = sorted(j for j in jobs if j in self.names)
        if hits:
            return hits
        for prefix, svc in SERVICE_PREFIXES.items():
            if metric.startswith(prefix):
                return [svc]
        if metric.startswith(("http_", "up", "process_", "jvm_", "nodejs_", "go_")) and not jobs:
            return ["all-scraped"]
        return []

    def capable(self, vs, metric):
        """Whether this selector would read series of a catalog service or tenant workload."""
        if metric in self.rec_capable:
            return self.rec_capable[metric]
        return bool(self.services_for(vs, metric))

    def tenant_has(self, vs, metric):
        jobs = self.tenant_series.get(metric)
        if not jobs:
            return False
        return any(label_admits(vs, "job", j) is not False for j in jobs)


def analyse(ctx, expr):
    """Metrics read, services evaluated and tenant scope of one PromQL expression."""
    tree = parse(expr)
    if tree is None:
        names = sorted(set(re.findall(r"\b([a-zA-Z_:][a-zA-Z0-9_:]*)\s*[{\[]", expr)))
        return {"metrics": names, "services": [], "scope": "unparsed", "pinned": [],
                "tenant_series": [], "keeps_namespace": False}
    metrics, services, pinned, tenant_series = [], set(), set(), set()
    rejected = admitted_capable = False
    for vs in selectors(tree):
        metric = selector_name(vs)
        if not metric:
            continue
        metrics.append(metric)
        services.update(ctx.services_for(vs, metric))
        admits = [label_admits(vs, lbl, NAMESPACE) for lbl in ("namespace", "exported_namespace")]
        if False in admits:
            rejected = True
            pinned.update(pinned_namespaces(vs))
            continue
        if ctx.tenant_has(vs, metric):
            tenant_series.add(metric)
        if ctx.capable(vs, metric):
            admitted_capable = True
    if rejected:
        scope = "other-tenants-only"
    elif tenant_series:
        scope = "selects-tenant"
    elif admitted_capable:
        scope = "selects-tenant-when-emitted"
    else:
        scope = "not-tenant-signal"
    return {"metrics": sorted(set(metrics)), "services": sorted(services), "scope": scope,
            "pinned": sorted(pinned), "tenant_series": sorted(tenant_series),
            "keeps_namespace": keeps_label(tree, "namespace")}


# ---------------------------------------------------------------- Alertmanager
MATCHER_RE = re.compile(r'^\s*([A-Za-z_][A-Za-z0-9_]*)\s*(=~|!~|!=|=)\s*"?(.*?)"?\s*$')
OPS = {"=": "Equal", "!=": "NotEqual", "=~": "Re", "!~": "NotRe"}


def route_matchers(route):
    out = []
    for m in route.get("matchers", []) or []:
        k, op, v = MATCHER_RE.match(m).groups()
        out.append((k, OPS[op], v))
    for k, v in (route.get("match") or {}).items():
        out.append((k, "Equal", str(v)))
    for k, v in (route.get("match_re") or {}).items():
        out.append((k, "Re", str(v)))
    return out


def route_alert(route, labels, path=None):
    """Receivers an alert reaches in an Alertmanager route tree (continue honoured)."""
    path = path or ["root"]
    hits = []
    for i, child in enumerate(route.get("routes", []) or []):
        if all(matches(op, v, labels.get(k, "")) for k, op, v in route_matchers(child)):
            sub = route_alert(child, labels, path + [f"routes[{i}]"]) or [
                (child.get("receiver", route.get("receiver")), path + [f"routes[{i}]"])]
            hits.extend(sub)
            if not child.get("continue"):
                return hits
    return hits or [(route.get("receiver"), path)]


def redact_ns(value):
    def sub(m):
        return m.group(0) if m.group(0) in NAMED_NAMESPACES else "otterworks-<other-tenant>"
    return re.sub(r"otterworks-[a-z0-9-]+", sub, value)


def redact_receiver(name, route_ns):
    if route_ns and route_ns not in NAMED_NAMESPACES:
        return "<other-tenant-receiver>"
    return name


def describe_tree(route, receivers):
    redacted = set()

    def walk(r):
        node = {"receiver": r.get("receiver")}
        ms = [f"{k}{ {'Equal': '=', 'NotEqual': '!=', 'Re': '=~', 'NotRe': '!~'}[op]}\"{redact_ns(v)}\""
              for k, op, v in route_matchers(r)]
        ns = next((v for k, op, v in route_matchers(r) if k == "namespace"), None)
        if redact_receiver(node["receiver"], ns) != node["receiver"]:
            redacted.add(node["receiver"])
            node["receiver"] = redact_receiver(node["receiver"], ns)
        if ms:
            node["matchers"] = ms
        if r.get("continue"):
            node["continue"] = True
        for key in ("group_by", "group_wait", "group_interval", "repeat_interval"):
            if key in r:
                node[key] = r[key]
        kids = [walk(c) for c in r.get("routes", []) or []]
        if kids:
            node["routes"] = kids
        return node

    tree = walk(route)
    rx = {}
    for rcv in receivers:
        kinds = sorted(k.replace("_configs", "") for k in rcv if k.endswith("_configs"))
        name = "<other-tenant-receiver>" if rcv["name"] in redacted else rcv["name"]
        rx[name] = kinds or ["none (drops)"]
    return tree, rx


# ---------------------------------------------------------------- entries
def links(annotations):
    return {k: v for k, v in (annotations or {}).items()
            if k in LINK_KEYS or (isinstance(v, str) and v.startswith("http"))}


def entry(ctx, *, eid, kind, name, source, expr, for_=None, labels=None, annotations=None):
    a = analyse(ctx, expr) if expr else {"metrics": [], "services": [], "scope": "unparsed",
                                         "pinned": [], "tenant_series": [], "keeps_namespace": False}
    labels = dict(labels or {})
    e = {"id": eid, "kind": kind, "name": name, "source": source, "expr": expr}
    if kind == "alert":
        e["for"] = for_ or "0s"
        e["severity"] = labels.get("severity")
    e["labels"] = labels
    if kind == "alert":
        e["annotations"] = annotations or {}
        e["links"] = links(annotations)
    e["metrics_read"] = a["metrics"]
    e["services"] = a["services"]
    e["tenant"] = {"scope": a["scope"]}
    if a["pinned"]:
        e["tenant"]["pinned_namespaces"] = [redact_ns(n) for n in a["pinned"]]
    if a["tenant_series"]:
        e["tenant"]["tenant_series_today"] = a["tenant_series"]
    if a["scope"] in ("selects-tenant", "selects-tenant-when-emitted") and not a["keeps_namespace"]:
        e["tenant"]["namespace_aggregated_away"] = True
    if a["scope"] == "not-tenant-signal":
        e["tenant"]["reason"] = "Reads no series emitted by the catalog services or tenant workloads."
    elif a["scope"] == "other-tenants-only":
        e["tenant"]["reason"] = "A namespace matcher excludes otterworks-clickhouse."
    e["_keeps_namespace"] = a["keeps_namespace"]
    return e


def git_prom_entries(ctx):
    out = []
    for system, rel in GIT_PROM_FILES:
        doc = yaml.safe_load((ROOT / rel).read_text())
        groups = doc.get("spec", doc)["groups"]
        for g in groups:
            for idx, r in enumerate(g["rules"]):
                kind = "alert" if "alert" in r else "record"
                name = r.get("alert") or r.get("record")
                src = {"system": system, "file": rel, "group": g["name"], "index": idx,
                       "interval": g.get("interval")}
                if not src["interval"]:
                    del src["interval"]
                out.append(entry(ctx, eid=f"git:{rel}:{g['name']}:{name}:{idx}", kind=kind,
                                 name=name, source=src, expr=r["expr"].strip(),
                                 for_=r.get("for"), labels=r.get("labels"),
                                 annotations=r.get("annotations")))
    return out


def scope_expr(expr, namespace):
    """Python port of document-service.scopeExpr (_helpers.tpl)."""
    m = f'namespace="{namespace}"'
    expr = re.sub(r"\b((?:http|otterworks)_[a-z0-9_]+|ALERTS)\{", lambda x: f"{x.group(1)}{{{m}, ", expr)
    return re.sub(r"\b((?:http|otterworks)_[a-z0-9_]+)\b([^{a-z0-9_]|$)",
                  lambda x: f"{x.group(1)}{{{m}}}{x.group(2)}", expr)


def grafana_entries(ctx):
    rel = "observability/grafana/provisioning/alerting/alert-rules.yml"
    doc = yaml.safe_load((ROOT / rel).read_text())
    out = []
    for g in doc["groups"]:
        for idx, r in enumerate(g["rules"]):
            queries = [d for d in r["data"] if d.get("datasourceUid") not in ("__expr__", "-100")]
            stages = [d for d in r["data"] if d not in queries]
            expr = "\n".join(q["model"].get("expr", "") for q in queries).strip()
            e = entry(ctx, eid=f"git:{rel}:{g['name']}:{r['uid']}", kind="alert", name=r["title"],
                      source={"system": "compose-grafana", "file": rel, "folder": g.get("folder"),
                              "group": g["name"], "uid": r["uid"], "interval": g.get("interval"),
                              "condition": r.get("condition"),
                              "expression_stages": [{"refId": s["refId"], **{k: v for k, v in s["model"].items()
                                                     if k in ("type", "reducer", "expression", "conditions")}}
                                                    for s in stages]},
                      expr=expr, for_=r.get("for"), labels=r.get("labels"), annotations=r.get("annotations"))
            e["no_data_state"] = r.get("noDataState")
            e["exec_err_state"] = r.get("execErrState")
            out.append(e)
    return out


def cloudwatch_entries(ctx):
    items = [
        ("infrastructure/terraform/cloud-worker/monitoring.tf", "aws_cloudwatch_metric_alarm.dlq_depth",
         "otterworks-cw-notifications-dlq-depth",
         "Sum(AWS/SQS ApproximateNumberOfMessagesVisible{QueueName=<dlq>}) >= 1 over 1x60s",
         ["AWS/SQS ApproximateNumberOfMessagesVisible"], ["notification-service"]),
        ("infrastructure/terraform/legacy-portal-serverless/alarms.tf", "aws_cloudwatch_metric_alarm.api_5xx_rate",
         "${local.name}-api-5xx-rate", "IF(requests > 0, 100 * errors / requests, 0) > var.alarm_5xx_rate_percent, 2 of 3 x 60s",
         ["AWS/ApiGateway 5xx", "AWS/ApiGateway Count"], []),
        ("infrastructure/terraform/legacy-portal-serverless/alarms.tf", "aws_cloudwatch_metric_alarm.lambda_errors",
         "${local.name}-lambda-errors", "SUM(AWS/Lambda Errors of each context function) >= 1, 2 of 3 x 60s",
         ["AWS/Lambda Errors"], []),
        ("infrastructure/terraform/legacy-portal-serverless/alarms.tf", "aws_cloudwatch_composite_alarm.page",
         "${local.name}-page", 'ALARM("<api-5xx-rate>") OR ALARM("<lambda-errors>")', [], []),
    ]
    out = []
    for rel, res, name, expr, metrics, services in items:
        out.append({
            "id": f"git:{rel}:{res}", "kind": "alert", "name": name,
            "source": {"system": "aws-cloudwatch", "file": rel, "resource": res},
            "expr": expr, "for": "see expr (CloudWatch evaluation periods)", "severity": None,
            "labels": {}, "annotations": {}, "links": {}, "metrics_read": metrics, "services": services,
            "tenant": {"scope": "other-tenants-only",
                       "reason": ("CloudWatch alarm on the cloud-worker tenant's SQS DLQ (otterworks-cloud-worker); "
                                  "tenants have SNS/SQS eventing disabled, so it never sees otterworks-clickhouse."
                                  if "cloud-worker" in rel else
                                  "Legacy serverless portal (API Gateway + Lambda); no delivery-catalog service.")},
            "routing": {"system": "aws-cloudwatch",
                        "receiver": ("EventBridge rule otterworks-cw-dlq-alarm-to-devin (cloudworker/scenario.yaml); "
                                     "alarm actions are managed outside Terraform (ignore_changes=actions_enabled)"
                                     if "cloud-worker" in rel else
                                     "none in Terraform (no alarm_actions); composite alarm is the page")},
            "_keeps_namespace": False})
    return out


def live_entries(ctx):
    data = json.loads((ctx.live / "prom-rules-api.json").read_text())["data"]["groups"]
    crs = yaml.safe_load((ctx.live / "promrules.yaml").read_text())["items"]
    by_file = {}
    for cr in crs:
        md = cr["metadata"]
        by_file[f"{md['namespace']}-{md['name']}-{md['uid']}.yaml"] = (md["namespace"], md["name"])
    out = []
    for g in data:
        fname = g["file"].split("/")[-1]
        ns, crname = by_file.get(fname, ("?", fname))
        for idx, r in enumerate(g["rules"]):
            kind = "alert" if r["type"] == "alerting" else "record"
            dur = r.get("duration", 0)
            e = entry(ctx, eid=f"live:{ns}/{crname}:{g['name']}:{r['name']}:{idx}", kind=kind,
                      name=r["name"], source={"system": "shared-prometheus", "prometheusrule": f"{ns}/{crname}",
                                              "group": g["name"], "index": idx,
                                              "interval": f"{int(g['interval'])}s",
                                              "in_git": in_git(ns, crname)},
                      expr=r["query"], for_=f"{int(dur)}s" if dur else "0s",
                      labels=r.get("labels"), annotations=r.get("annotations"))
            e["live"] = {"health": r.get("health")}
            if kind == "alert":
                e["live"]["state"] = r.get("state")
                firing = [a for a in r.get("alerts", []) if a["labels"].get("namespace") == NAMESPACE]
                if firing:
                    e["live"]["tenant_alerts"] = [{"state": a["state"], "activeAt": a.get("activeAt"),
                                                   "labels": a["labels"]} for a in firing]
            out.append(e)
    return out


def in_git(ns, name):
    if ns == "otterworks-incident" and name == "document-service-incident":
        return "infrastructure/helm/document-service/templates/prometheusrule.yaml (+ files/incident_alerts.yml)"
    if ns == "monitoring" and name.startswith("prometheus-"):
        return "no (kube-prometheus-stack Helm chart defaults)"
    return "no (applied to the shared cluster outside this repo)"


# ---------------------------------------------------------------- routing
def apply_routing(ctx, entries, live_am):
    tmpl = yaml.safe_load((ROOT / "observability/alertmanager/alertmanager.yml.tmpl").read_text())
    oncall = yaml.safe_load((ROOT / "incident/oncall/alertmanager.yaml").read_text())
    for e in entries:
        if "routing" in e:
            continue
        sysname = e["source"]["system"]
        if e["kind"] == "record":
            e["routing"] = {"system": "n/a", "receiver": "none (recording rule; feeds other rules/dashboards)"}
            continue
        labels = {"alertname": e["name"], **{k: str(v) for k, v in e["labels"].items()}}
        if sysname == "compose-grafana":
            team = labels.get("team") == "otterworks"
            e["routing"] = {"system": "compose-grafana",
                            "policy": "team=otterworks" if team else "root",
                            "receiver": "Default (webhook POST http://admin-service:8089/api/v1/admin/alerts/ingest, "
                                        "Bearer $ALERT_WEBHOOK_SECRET)"}
            continue
        if sysname == "compose-prometheus":
            hits = route_alert(tmpl["route"], labels)
            e["routing"] = {"system": "compose-alertmanager (observability/alertmanager/alertmanager.yml.tmpl)",
                            "receiver": [h[0] for h in hits], "route": [".".join(h[1]) for h in hits]}
            continue
        if sysname == "oncall-prometheusrule":
            labels.setdefault("namespace", "otterworks-oncall")
            hits = route_alert(oncall["route"], labels)
            e["routing"] = {"system": "oncall-alertmanager (incident/oncall/alertmanager.yaml)",
                            "receiver": [h[0] for h in hits], "route": [".".join(h[1]) for h in hits]}
            continue
        # shared-prometheus and the document-service chart route through the shared Alertmanager.
        scope = e["tenant"]["scope"]
        if sysname == "document-service-chart":
            ns_values = ["otterworks-incident", "otterworks-main", NAMESPACE]
        elif "namespace" in labels:
            ns_values = [labels["namespace"]]
        elif scope in ("selects-tenant", "selects-tenant-when-emitted") and e["_keeps_namespace"]:
            ns_values = [NAMESPACE]
        elif e["tenant"].get("pinned_namespaces") and e["_keeps_namespace"]:
            ns_values = [n for n in e["tenant"]["pinned_namespaces"]]
        else:
            ns_values = [None]
        results = []
        for ns in ns_values:
            lab = dict(labels)
            if ns:
                lab["namespace"] = ns
            hits = route_alert(live_am["route"], lab)
            for rcv, path in hits:
                route_ns = ns
                results.append({"namespace": redact_ns(ns) if ns else "(no namespace label)",
                                "receiver": redact_receiver(rcv, route_ns), "route": ".".join(path)})
        e["routing"] = {"system": "shared-alertmanager (monitoring/prometheus-alertmanager)", "routes": results}


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--live", type=Path, required=True, help="directory of read-only cluster dumps")
    ap.add_argument("--captured-at", default=None)
    args = ap.parse_args()
    ctx = Context(args.live)

    for _ in range(4):  # resolve recording-rule chains
        rules = git_prom_entries(ctx) + live_entries(ctx)
        for e in rules:
            if e["kind"] != "record":
                continue
            ok = e["tenant"]["scope"] in ("selects-tenant", "selects-tenant-when-emitted") and e["_keeps_namespace"]
            ctx.rec_capable[e["name"]] = ctx.rec_capable.get(e["name"], False) or ok
            ctx.rec_services.setdefault(e["name"], set()).update(e["services"])
    git = git_prom_entries(ctx) + grafana_entries(ctx) + cloudwatch_entries(ctx)
    live = live_entries(ctx)

    # The chart copy is the source of what the live incident rule renders; show the
    # tenant-scoped form each chart rule would take if enabled for this tenant.
    for e in git:
        if e["source"]["system"] == "document-service-chart":
            e["expr_scoped_for_tenant"] = scope_expr(e["expr"], NAMESPACE)
            e["tenant"] = {"scope": "other-tenants-only",
                           "reason": "monitoring.rules.enabled is true only in tenant-values/incident and "
                                     "tenant-values/main; tenant-values/clickhouse leaves the chart default (false), "
                                     "and every selector is scoped to the release namespace.",
                           "enabled_for": ["otterworks-incident (live)", "otterworks-main (values; not live)"]}
        elif e["source"]["system"] in ("compose-prometheus", "compose-grafana"):
            if_loaded = e["tenant"].pop("scope")
            e["tenant"] = {"scope": "compose-only", "if_loaded_in_cluster": if_loaded, **e["tenant"],
                           "evaluated_by": "local docker-compose " + e["source"]["system"].split("-")[1].title()
                                           + " only; neither the shared Prometheus nor the shared Grafana loads it"}
            e["tenant"].pop("tenant_series_today", None)
        elif e["source"]["system"] == "oncall-prometheusrule":
            e["tenant"] = {"scope": "other-tenants-only", "pinned_namespaces": ["otterworks-oncall"],
                           "reason": "Every selector pins namespace=\"otterworks-oncall\"; not applied to the shared cluster."}

    am = json.loads((ctx.live / "am-status.json").read_text())
    live_am = yaml.safe_load(am["config"]["original"])
    apply_routing(ctx, git + live, live_am)
    for e in git + live:
        e.pop("_keeps_namespace", None)
        if "selects-tenant-when-emitted" in (e["tenant"]["scope"], e["tenant"].get("if_loaded_in_cluster")) \
                and "reason" not in e["tenant"]:
            missing = [s for s in e["services"] if s in ctx.names and s not in ctx.deployed]
            e["tenant"]["reason"] = ("Selectors admit otterworks-clickhouse but the tenant emits none of the "
                                     "series today" + (f"; reads services not deployed here: {missing}" if missing else ""))

    tree, receivers = describe_tree(live_am["route"], live_am["receivers"])
    groups = json.loads((ctx.live / "prom-rules-api.json").read_text())["data"]["groups"]
    scopes = {}
    for e in git + live:
        scopes.setdefault(e["source"]["system"], {}).setdefault(e["tenant"]["scope"], 0)
        scopes[e["source"]["system"]][e["tenant"]["scope"]] += 1

    doc = {
        "apiVersion": "otterworks.io/migration-inventory/v1",
        "kind": "AlertInventory",
        "tenant": TENANT,
        "namespace": NAMESPACE,
        "captured_at": args.captured_at or dt.datetime.now(dt.UTC).strftime("%Y-%m-%dT%H:%MZ"),
        "generator": "observability/migration/inventory/build_alerts.py",
        "summary": {
            "entries": len(git) + len(live),
            "git_entries": len(git),
            "live_entries": len(live),
            "live_rule_groups": len(groups),
            "by_system_and_scope": scopes,
            "tenant_rules_in_baseline": 0,
            "finding": ("No rule or route targets otterworks-clickhouse by name. What evaluates the tenant today is "
                        "the cluster-wide kube-prometheus-stack rules (workload, container, TargetDown) and the "
                        "otterworks-reliability rules that exclude only otterworks-main; all route to the shared "
                        "Alertmanager's 'null' receiver because none carries page=\"devin\"."),
        },
        "scope_legend": {
            "selects-tenant": "Evaluates series from otterworks-clickhouse today (live tenant series listed).",
            "selects-tenant-when-emitted": "Selectors admit the tenant, but no tenant series exist yet (service not "
                                           "deployed, or metric not exported/emitted).",
            "other-tenants-only": "Pinned to other namespaces/tenants (or not deployed there); never evaluates this tenant.",
            "not-tenant-signal": "Reads only cluster, node, control-plane or monitoring-stack metrics.",
            "compose-only": "Evaluated only by the local docker-compose stack; if_loaded_in_cluster gives the scope it "
                            "would have against the shared cluster's series.",
        },
        "services": [{
            "name": s["name"],
            "kind": "frontend" if s["context"].startswith("frontend/") else "backend",
            "profile": "core" if s.get("core") else "full",
            "deployed_in_tenant": s["name"] in ctx.deployed,
            "servicemonitor_in_tenant": s["name"] in ctx.monitored,
            **({"note": "Not deployed in otterworks-clickhouse today (core profile); in scope for the full-catalog "
                        "OpenTelemetry rollout."} if s["name"] not in ctx.deployed else {}),
            "rules": sorted({e["id"] for e in git + live if s["name"] in e["services"]
                             or ("all-workloads" in e["services"] and e["tenant"]["scope"] == "selects-tenant")}),
        } for s in ctx.catalog],
        "sources": sources(ctx, groups),
        "routing": {
            "shared_alertmanager": {"location": "monitoring/prometheus-alertmanager (read-only)",
                                    "route": tree, "receivers": receivers,
                                    "tenant_route": "none: alerts with namespace=\"otterworks-clickhouse\" fall to "
                                                    "'devin-oncall' only with page=\"devin\", otherwise 'null'."},
            "shared_grafana": {"location": "monitoring/prometheus-grafana (read-only)",
                               "alert_rules": 0, "contact_points": 0,
                               "policy": {"receiver": "empty", "group_by": ["grafana_folder", "alertname"]},
                               "datasources": ["Prometheus (prometheus-prometheus.monitoring)",
                                               "Alertmanager (handleGrafanaManagedAlerts=false)",
                                               "Loki: Observability Migration (loki.otterworks-clickhouse)"]},
            "compose_alertmanager": {"location": "observability/alertmanager/alertmanager.yml.tmpl",
                                     "route": describe_tree(tmpl_route(), [])[0],
                                     "receivers": {"sink": ["webhook (local alert-sink)"],
                                                   "devin-oncall": ["webhook ($DEVIN_WEBHOOK_URL, dropped when unset)"],
                                                   "slack-oncall": ["slack ($SLACK_WEBHOOK_URL)"]}},
            "compose_grafana": {"location": "observability/grafana/provisioning/alerting/",
                                "policy": {"matchers": ["team=otterworks"], "receiver": "Default",
                                           "group_by": ["alertname", "affected_service"]},
                                "contact_points": {"Default": ["webhook http://admin-service:8089/api/v1/admin/alerts/ingest"]}},
            "oncall_alertmanager": {"location": "incident/oncall/alertmanager.yaml (otterworks-oncall; not live)",
                                    "route": describe_tree(yaml.safe_load((ROOT / "incident/oncall/alertmanager.yaml")
                                                                          .read_text())["route"], [])[0]},
        },
        "rules": git + live,
    }
    header = ("# Generated by observability/migration/inventory/build_alerts.py from git and read-only\n"
              "# dumps of the shared cluster; see README.md. Regenerate rather than hand-edit.\n")
    OUT.write_text(header + yaml.safe_dump(doc, sort_keys=False, width=110, allow_unicode=True))
    print(f"wrote {OUT.relative_to(ROOT)}: {len(git)} git + {len(live)} live entries")


def tmpl_route():
    return yaml.safe_load((ROOT / "observability/alertmanager/alertmanager.yml.tmpl").read_text())["route"]


def sources(ctx, groups):
    crs = yaml.safe_load((ctx.live / "promrules.yaml").read_text())["items"]
    return [
        {"source": "observability/prometheus/alerts.yml", "evaluated_by": "local Compose Prometheus (rule_files)",
         "applies_to_tenant": "no today",
         "note": "Generic (no namespace matcher); not loaded by the shared Prometheus. Would select every tenant if loaded."},
        {"source": "observability/prometheus/recording_rules.yml", "evaluated_by": "local Compose Prometheus (rule_files)",
         "applies_to_tenant": "no today", "note": "Same as alerts.yml."},
        {"source": "observability/prometheus/incident_alerts.yml",
         "evaluated_by": "local Compose Prometheus (mounted by docker-compose.infra.yml)",
         "applies_to_tenant": "no", "note": "Synced copy is the document-service chart's files/incident_alerts.yml."},
        {"source": "infrastructure/helm/document-service/templates/prometheusrule.yaml",
         "evaluated_by": "shared Prometheus via PrometheusRule <release>-incident",
         "applies_to_tenant": "no — applies to other tenants only",
         "note": "Enabled for otterworks-incident (live: otterworks-incident/document-service-incident) and "
                 "otterworks-main (values set, no live PrometheusRule). Disabled for clickhouse."},
        {"source": "observability/grafana/provisioning/alerting/", "evaluated_by": "local Compose Grafana",
         "applies_to_tenant": "no", "note": "Shared Grafana has no provisioned or UI-managed alert rules."},
        {"source": "incident/oncall/prometheus.yaml + alertmanager.yaml",
         "evaluated_by": "platform on-call stack in otterworks-oncall (not present in the shared cluster)",
         "applies_to_tenant": "no — pinned to otterworks-oncall"},
        {"source": "infrastructure/terraform/cloud-worker/monitoring.tf, legacy-portal-serverless/alarms.tf",
         "evaluated_by": "AWS CloudWatch", "applies_to_tenant": "no — cloud-worker tenant / legacy portal"},
        {"source": "shared Prometheus PrometheusRules (ruleSelector={}, ruleNamespaceSelector={})",
         "evaluated_by": "monitoring/prometheus-prometheus, evaluation_interval 30s",
         "applies_to_tenant": "partly — see per-rule tenant.scope",
         "prometheusrules": sorted(f"{redact_ns(c['metadata']['namespace'])}/{c['metadata']['name']}" for c in crs),
         "note": "Includes the cluster-wide kube-prometheus-stack defaults, otterworks-reliability (shared SLO/capacity "
                 "rules), odl-observability-rules (ODL tenant) and the incident tenant's document-service rule."},
        {"source": "tenant Loki ruler (loki.otterworks-clickhouse)", "evaluated_by": "Loki ruler",
         "applies_to_tenant": "n/a — none defined",
         "note": "Loki config sets rules_directory /loki/rules; /prometheus/api/v1/rules returns no groups; "
                 "the baseline chart ships no ruler rules."},
        {"source": "AlertmanagerConfig / PrometheusRule objects in otterworks-clickhouse",
         "applies_to_tenant": "n/a — none exist"},
    ]


if __name__ == "__main__":
    main()
