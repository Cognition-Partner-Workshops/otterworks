import copy
import re
import runpy
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts/route-observability-quota-alerts.py"

LIVE_SHAPE = {
    "route": {"receiver": "null", "routes": [
        {"receiver": "null", "matchers": ['alertname="Watchdog"']},
        {"receiver": "odl-devin-oncall", "matchers": ['page="devin"', 'namespace="otterworks-odl"']},
        {"receiver": "devin-oncall", "matchers": ['page="devin"'], "group_wait": "10s"},
    ]},
    "receivers": [
        {"name": "null"},
        {"name": "devin-oncall",
         "webhook_configs": [{"url_file": "/etc/alertmanager/secrets/w/url", "send_resolved": True}],
         "pagerduty_configs": [{"routing_key_file": "/etc/alertmanager/secrets/p/key"}]},
        {"name": "odl-devin-oncall", "webhook_configs": [{"url_file": "/x"}]},
    ],
}


def updated_config(config):
    return runpy.run_path(str(SCRIPT))["updated_config"](config)


def test_quota_route_precedes_page_route_and_skips_pagerduty():
    updated = updated_config(LIVE_SHAPE)
    names = [r["receiver"] for r in updated["route"]["routes"]]
    assert names == ["null", "odl-devin-oncall", "clickhouse-quota-devin", "devin-oncall"]
    receiver = next(r for r in updated["receivers"] if r["name"] == "clickhouse-quota-devin")
    assert "pagerduty_configs" not in receiver
    assert receiver["webhook_configs"] == LIVE_SHAPE["receivers"][1]["webhook_configs"]
    assert [r for r in updated["route"]["routes"] if r["receiver"] == "devin-oncall"] == \
        LIVE_SHAPE["route"]["routes"][2:]


def test_quota_route_is_idempotent_and_refuses_drift():
    once = updated_config(LIVE_SHAPE)
    assert updated_config(once) == once
    drifted = copy.deepcopy(once)
    drifted["route"]["routes"][2]["repeat_interval"] = "1h"
    with pytest.raises(ValueError):
        updated_config(drifted)


def test_quota_alert_has_headroom_under_tenant_cpu_quota():
    # Observability requests plus the core profile must stay under KubeQuotaAlmostFull's 90%
    # of the 1-CPU quota the baseline deploy sets, or the tenant alerts at rest.
    stack = (REPO / "infrastructure/helm/observability-baseline/templates/stack.yaml").read_text()
    cpus = [int(m) for m in re.findall(r'"cpu" "(\d+)m"', stack)]
    assert sum(cpus) <= 300
