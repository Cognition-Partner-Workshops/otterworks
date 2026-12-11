#!/usr/bin/env python3
import base64
import json
import sys
from urllib.error import HTTPError
from urllib.request import Request, urlopen


def main():
    creds = json.load(sys.stdin)
    pair = f"{creds['grafana_user']}:{creds['grafana_password']}"
    auth = base64.b64encode(pair.encode()).decode()
    endpoint = "https://grafana.otterworks.app/api/datasources"
    datasource = {
        "uid": "ow-observability-loki",
        "name": "Loki: Observability Migration",
        "type": "loki",
        "access": "proxy",
        "url": "http://loki.otterworks-clickhouse.svc.cluster.local:3100",
    }

    def request(path="", payload=None):
        headers = {"Authorization": f"Basic {auth}", "Content-Type": "application/json"}
        body = json.dumps(payload).encode() if payload is not None else None
        with urlopen(Request(endpoint + path, body, headers), timeout=20) as response:
            return json.load(response)

    try:
        current = request(f"/uid/{datasource['uid']}")
    except HTTPError as exc:
        if exc.code != 404:
            raise
        current = request(payload=datasource)["datasource"]
    if any(current[key] != datasource[key] for key in ("type", "url", "uid")):
        raise SystemExit("Existing Grafana data source does not match the tenant Loki service")
    print(f"Grafana data source: {current['uid']}")


if __name__ == "__main__":
    main()
