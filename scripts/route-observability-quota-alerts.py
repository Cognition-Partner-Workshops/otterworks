#!/usr/bin/env python3
"""Route the clickhouse tenant's ResourceQuota alerts to Devin on-call instead of the null default.

KubeQuota* alerts carry no page="devin" label, so they fall through to the top-level null
receiver. This inserts one tenant-scoped route ahead of the page="devin" route, sending them to
a webhook-only copy of devin-oncall (no PagerDuty). The existing devin-oncall route and receiver
stay untouched so other routing scripts that require exactly one of each keep working.
"""

import base64
import copy
import json
import subprocess
import sys

NAMESPACE = "otterworks-clickhouse"
RECEIVER = "clickhouse-quota-devin"
ROUTE = {
    "receiver": RECEIVER,
    "matchers": [f'namespace="{NAMESPACE}"',
                 'alertname=~"KubeQuotaAlmostFull|KubeQuotaFullyUsed|KubeQuotaExceeded"'],
    "group_by": ["namespace", "alertname", "resource"],
    "repeat_interval": "12h",
}


def updated_config(config):
    updated = copy.deepcopy(config)
    routes = updated.get("route", {}).get("routes", [])
    oncall_routes = [r for r in routes if r.get("receiver") == "devin-oncall"]
    oncall_receivers = [r for r in updated.get("receivers", []) if r["name"] == "devin-oncall"]
    if len(oncall_routes) != 1 or len(oncall_receivers) != 1:
        raise ValueError("Expected exactly one top-level devin-oncall route and receiver")
    webhooks = oncall_receivers[0].get("webhook_configs", [])
    if len(webhooks) != 1:
        raise ValueError("Expected exactly one devin-oncall webhook")
    receiver = {"name": RECEIVER, "webhook_configs": copy.deepcopy(webhooks)}
    existing_receivers = [r for r in updated["receivers"] if r["name"] == RECEIVER]
    existing_routes = [r for r in routes if r.get("receiver") == RECEIVER]
    if existing_receivers or existing_routes:
        if (existing_receivers != [receiver] or existing_routes != [ROUTE]
                or routes.index(existing_routes[0]) > routes.index(oncall_routes[0])):
            raise ValueError("Existing quota route or receiver differs; refusing to overwrite it")
        return updated
    routes.insert(routes.index(oncall_routes[0]), copy.deepcopy(ROUTE))
    updated["receivers"].append(receiver)
    return updated


def kubectl_json(*args):
    return json.loads(subprocess.check_output(["kubectl", "-n", "monitoring", *args, "-o", "json"]))


def main():
    import yaml

    dry_run = "--dry-run" in sys.argv[1:]
    spec = kubectl_json("get", "alertmanager", "prometheus-alertmanager")["spec"]
    name = spec.get("configSecret")
    if not name:
        raise SystemExit("Alertmanager has no configSecret; the Helm-managed config would overwrite this route")
    secret = kubectl_json("get", "secret", name)
    config = yaml.safe_load(base64.b64decode(secret["data"]["alertmanager.yaml"]))
    updated = updated_config(config)
    if updated == config:
        print(f"{RECEIVER} route already present in {name}")
        return
    print(yaml.safe_dump({"secret": name, "insert_route": ROUTE, "add_receiver": RECEIVER}, sort_keys=False))
    if dry_run:
        return
    rendered = base64.b64encode(yaml.safe_dump(updated, sort_keys=False).encode()).decode()
    patch = {"metadata": {"resourceVersion": secret["metadata"]["resourceVersion"]},
             "data": {"alertmanager.yaml": rendered}}
    result = subprocess.run(["kubectl", "-n", "monitoring", "patch", "secret", name, "--type=merge",
                             "--patch-file=/dev/stdin"], input=json.dumps(patch), text=True,
                            capture_output=True)
    if result.returncode:
        raise SystemExit(f"Secret patch failed (kubectl exit {result.returncode}); output withheld")


if __name__ == "__main__":
    main()
