import json
import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest

sys.path.insert(0, str(Path(__file__).parents[3]))

from procs.harness import demo


def test_live_snapshots_compare_catalog_independent_of_order(monkeypatch):
    plan = {"code": "STARTER", "tier": "starter", "monthly_fee": "49.00", "included_units": 100}
    other_plan = {**plan, "code": "GROWTH"}
    responses = {
        (8109, "/health"): {"status": "UP"},
        (12109, "/health"): {"status": "healthy"},
        (8109, "/plans"): [plan, other_plan],
        (12109, "/api/plans"): [other_plan, plan],
    }
    monkeypatch.setattr(demo, "get_json", lambda port, path: responses[port, path])
    legacy_health, legacy = demo.service_snapshot(8109, "/plans")
    modern_health, modern = demo.service_snapshot(12109, "/api/plans")
    assert legacy_health and modern_health
    assert demo.catalog_status(legacy, modern) == ("good", "Live catalog match · 2 plans")
    assert demo.catalog_status(legacy, modern[:1]) == ("bad", "Live plan catalogs differ")


def test_offline_service_is_not_a_catalog_mismatch(monkeypatch):
    def offline(_port, _path):
        raise ConnectionRefusedError

    monkeypatch.setattr(demo, "get_json", offline)
    assert demo.service_snapshot(8109, "/plans") == (False, None)
    assert demo.catalog_status(None, []) == ("neutral", "Live comparison unavailable")


def test_live_request_only_uses_loopback_and_does_not_follow_redirects(monkeypatch):
    connection = MagicMock()
    connection.return_value.getresponse.return_value.__enter__.return_value.status = 302
    monkeypatch.setattr(demo, "HTTPConnection", connection)

    with pytest.raises(OSError, match="Unexpected HTTP status: 302"):
        demo.get_json(8109, "/plans")
    connection.assert_called_once_with("127.0.0.1", 8109, timeout=2)
    connection.return_value.request.assert_called_once_with("GET", "/plans")


def test_report_keeps_skipped_scenarios_separate(tmp_path):
    report = tmp_path / "parity.json"
    assert "No readable replay report" in demo.render_report(report)
    report.write_text(json.dumps({
        "results": [{"module": "plans", "status": "FAIL"}, {"module": "rating", "status": "SKIP"}],
        "contract_errors": [],
    }))
    result = demo.render_report(report)
    assert "0 PASS" in result
    assert "1 FAIL" in result
    assert "1 SKIP" in result
    assert "1 rating skip" in result
