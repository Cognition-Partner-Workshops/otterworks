import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[3]))

from procs.harness import demo


def test_live_snapshots_compare_catalog_independent_of_order(monkeypatch):
    plan = {"code": "STARTER", "tier": "starter", "monthly_fee": "49.00", "included_units": 100}
    other_plan = {**plan, "code": "GROWTH"}
    responses = {
        "http://legacy/health": {"status": "UP"},
        "http://modern/health": {"status": "healthy"},
        "http://legacy/plans": [plan, other_plan],
        "http://modern/api/plans": [other_plan, plan],
    }
    monkeypatch.setattr(demo, "get_json", responses.__getitem__)
    legacy_health, legacy = demo.service_snapshot("http://legacy", "/plans")
    modern_health, modern = demo.service_snapshot("http://modern", "/api/plans")
    assert legacy_health and modern_health
    assert demo.catalog_status(legacy, modern) == ("good", "Live catalog match · 2 plans")
    assert demo.catalog_status(legacy, modern[:1]) == ("bad", "Live plan catalogs differ")


def test_offline_service_is_not_a_catalog_mismatch(monkeypatch):
    def offline(_url):
        raise ConnectionRefusedError

    monkeypatch.setattr(demo, "get_json", offline)
    assert demo.service_snapshot("http://legacy", "/plans") == (False, None)
    assert demo.catalog_status(None, []) == ("neutral", "Live comparison unavailable")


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
