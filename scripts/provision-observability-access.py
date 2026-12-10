#!/usr/bin/env python3
import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import secrets
import subprocess
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from xml.etree.ElementTree import Element, SubElement, tostring


NAMESPACE = "otterworks-clickhouse"
SECRET = "observability-access"
HOST = "https://clickhouse-sql.demo.otterworks.app"
APP = "https://api-t-clickhouse.demo.otterworks.app"
ORG = "org-81cfbfadc2fe4630a4fd30ab46054c50"
EXT_KEYS = ("OBS_READONLY_USER", "OBS_READONLY_PASSWORD", "CLICKHOUSE_RO_USER",
            "CLICKHOUSE_RO_PASSWORD", "REPLAY_TRIGGER_TOKEN")
ROOT = Path(__file__).resolve().parents[1]


def kubectl(*args, input=None):
    return subprocess.check_output(["kubectl", "-n", NAMESPACE, *args], input=input, text=True)


def request(url, body=None, headers=None):
    headers = headers or {}
    if body is not None:
        headers = {**headers, "Content-Type": "application/json"}
    try:
        with urlopen(Request(url, json.dumps(body).encode() if body is not None else None, headers), timeout=15) as response:
            return json.load(response)
    except HTTPError as error:
        raise SystemExit(f"{url.split('?')[0]}: HTTP {error.code}") from None


def cluster_credentials():
    existing = kubectl("get", "secret", SECRET, "--ignore-not-found", "-o", "json")
    if existing.strip():
        return {key: base64.b64decode(value).decode() for key, value in json.loads(existing)["data"].items()}
    data = {
        "OBS_READONLY_USER": "clickhouse-parity",
        "OBS_READONLY_PASSWORD": secrets.token_urlsafe(32),
        "CLICKHOUSE_RO_USER": "otterworks_workflow_ro",
        "CLICKHOUSE_RO_PASSWORD": secrets.token_urlsafe(32),
        "REPLAY_TRIGGER_TOKEN": secrets.token_urlsafe(32),
        "REPLAY_FIXTURE_EMAIL": f"observability-replay-{secrets.token_hex(8)}@example.test",
        "REPLAY_FIXTURE_PASSWORD": secrets.token_urlsafe(32),
    }
    request(APP + "/api/v1/auth/register", {
        "email": data["REPLAY_FIXTURE_EMAIL"], "password": data["REPLAY_FIXTURE_PASSWORD"],
        "displayName": "Observability replay fixture",
    })
    kubectl("create", "-f", "-", input=json.dumps({
        "apiVersion": "v1", "kind": "Secret", "metadata": {"name": SECRET}, "stringData": data,
    }))
    return data


def deploy(data):
    password_hash = hashlib.sha256(data["CLICKHOUSE_RO_PASSWORD"].encode()).hexdigest()
    user = "otterworks_workflow_ro"
    if data["CLICKHOUSE_RO_USER"] != user:
        raise SystemExit("Unexpected workflow SQL username")
    tables = ("otel_logs", "otel_traces", "otel_metrics_sum", "otel_metrics_gauge", "otel_metrics_histogram",
              "otel_metrics_exponential_histogram", "otel_metrics_summary", "otterworks_logs_v",
              "otterworks_metrics_v", "otterworks_traces_v")
    table_list = set(kubectl("exec", "deploy/clickstack", "--", "clickhouse-client",
                             "--query", "SHOW TABLES FROM default").split())
    if missing := {"otel_logs", "otel_traces", "otel_metrics_sum"} - table_list:
        raise SystemExit(f"ClickHouse telemetry tables missing: {', '.join(sorted(missing))}")
    config = Element("clickhouse")
    profile = SubElement(SubElement(config, "profiles"), user)
    for key, value in {
        "readonly": 1, "allow_ddl": 0, "max_threads": 2, "max_execution_time": 5,
        "max_result_rows": 5000, "max_result_bytes": 1048576,
        "max_rows_to_read": 5000000, "max_memory_usage": 134217728,
    }.items():
        SubElement(profile, key).text = str(value)
    account = SubElement(SubElement(config, "users"), user)
    SubElement(account, "password_sha256_hex").text = password_hash
    SubElement(SubElement(account, "networks"), "ip").text = "::/0"
    SubElement(account, "profile").text = user
    SubElement(account, "quota").text = "default"
    grants = SubElement(account, "grants")
    for table in tables:
        if table in table_list:
            SubElement(grants, "query").text = f"GRANT SELECT ON default.{table}"
    config_secret = "observability-access-clickhouse-user"
    kubectl("apply", "--server-side", "-f", "-", input=json.dumps({
        "apiVersion": "v1", "kind": "Secret", "metadata": {"name": config_secret},
        "data": {"user.xml": base64.b64encode(tostring(config, encoding="utf-8")).decode()},
    }))
    kubectl("patch", "deployment", "clickstack", "--type", "strategic", "-p", json.dumps({
        "spec": {"template": {"spec": {
            "volumes": [{"name": config_secret, "secret": {"secretName": config_secret}}],
            "containers": [{"name": "clickstack", "volumeMounts": [{
                "name": config_secret, "readOnly": True, "subPath": "user.xml",
                "mountPath": "/etc/clickhouse-server/users.d/otterworks-workflow-ro.xml",
            }]}],
        }}},
    }))
    print(kubectl("rollout", "status", "deploy/clickstack", "--timeout=150s").strip())
    subprocess.run(["helm", "upgrade", "--install", "observability-access",
                    str(ROOT / "infrastructure/helm/observability-access"), "-n", NAMESPACE,
                    "--wait", "--timeout", "150s"], check=True)


def publish(data):
    endpoint = f"https://api.devin.ai/v3/organizations/{ORG}/secrets"
    headers = {"Authorization": "Bearer " + os.environ["DEVIN_ENTERPRISE_API_KEY"]}
    existing = set()
    page = request(endpoint + "?first=100", headers=headers)
    while True:
        existing.update(item.get("key") for item in page["items"])
        if not page.get("has_next_page"):
            break
        page = request(endpoint + "?" + urlencode({"first": 100, "after": page["end_cursor"]}), headers=headers)
    for key in EXT_KEYS:
        if key in existing:
            print(f"Already present (not overwritten): {key}")
            continue
        request(endpoint, {"type": "key-value", "key": key, "value": data[key],
                           "is_sensitive": True, "note": f"ClickHouse demo tenant only: {HOST}"}, headers)
        print(f"Created EXT secret: {key}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--publish-ext", action="store_true")
    args = parser.parse_args()
    if args.publish_ext:
        data = json.loads(kubectl("get", "secret", SECRET, "-o", "json"))["data"]
        publish({key: base64.b64decode(data[key]).decode() for key in EXT_KEYS})
    else:
        deploy(cluster_credentials())


if __name__ == "__main__":
    main()
