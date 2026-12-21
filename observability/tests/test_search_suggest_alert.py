"""Verify SearchSuggestHighErrorRate alert rule scoping with promtool.

Extracts the exact PromQL expression, threshold, and `for` duration from
observability/grafana/provisioning/alerting/alert-rules.yml and evaluates it
against synthetic Prometheus time series using `promtool test rules`.
"""

from __future__ import annotations

import json
import pathlib
import shutil
import subprocess
import sys
import tempfile

import yaml

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
ALERT_RULES_PATH = REPO_ROOT / "observability/grafana/provisioning/alerting/alert-rules.yml"
CHAOS_DASHBOARD_PATH = REPO_ROOT / "observability/grafana/dashboards/chaos-scenarios.json"
PROMETHEUS_IMAGE = "prom/prometheus:v2.53.0"


def _load_suggest_rule() -> tuple[str, float, str]:
    """Return (promql_expr, threshold, for_duration) for SearchSuggestHighErrorRate."""
    config = yaml.safe_load(ALERT_RULES_PATH.read_text(encoding="utf-8"))
    for group in config["groups"]:
        for rule in group["rules"]:
            if rule.get("uid") == "search-suggest-errors":
                assert rule["title"] == "SearchSuggestHighErrorRate"
                expr = next(
                    item["model"]["expr"].strip()
                    for item in rule["data"]
                    if item["refId"] == "A"
                )
                threshold = next(
                    item["model"]["conditions"][0]["evaluator"]["params"][0]
                    for item in rule["data"]
                    if item["refId"] == "C"
                )
                return expr, float(threshold), str(rule["for"])
    raise AssertionError("search-suggest-errors rule not found in alert-rules.yml")


def _run_promtool(workdir: pathlib.Path, test_file: pathlib.Path) -> subprocess.CompletedProcess[str]:
    """Run `promtool test rules` using a local binary or Docker fallback."""
    if shutil.which("promtool"):
        cmd = ["promtool", "test", "rules", str(test_file)]
    else:
        cmd = [
            "docker",
            "run",
            "--rm",
            "-v",
            f"{workdir}:/tests:ro",
            "--entrypoint",
            "promtool",
            PROMETHEUS_IMAGE,
            "test",
            "rules",
            f"/tests/{test_file.name}",
        ]
    return subprocess.run(cmd, capture_output=True, text=True, check=False)


def test_dashboard_panels_match_suggest_scope() -> None:
    """Chaos Scenarios dashboard alert panels must also scope to /api/v1/search/suggest."""
    dashboard = json.loads(CHAOS_DASHBOARD_PATH.read_text(encoding="utf-8"))
    scoped_titles = {
        "Search Service Chaos Active",
        "Search Service 5xx Error Rate",
        "Search Service Alert State",
    }
    found = set()
    for panel in dashboard.get("panels", []):
        title = panel.get("title")
        if title in scoped_titles:
            found.add(title)
            expr = panel["targets"][0]["expr"]
            assert 'endpoint="/api/v1/search/suggest"' in expr, f"{title} missing endpoint filter: {expr}"
    assert found == scoped_titles


def test_search_suggest_alert_scoping_with_promtool() -> None:
    """Autocomplete 5xx > 5% fires; unrelated search-service 5xx stay quiet."""
    expr, threshold, for_duration = _load_suggest_rule()
    assert 'endpoint="/api/v1/search/suggest"' in expr
    assert threshold == 0.05
    assert for_duration == "1m"

    prom_rule_doc = {
        "groups": [
            {
                "name": "otterworks-chaos-scenarios",
                "interval": "30s",
                "rules": [
                    {
                        "alert": "SearchSuggestHighErrorRate",
                        "expr": f"({expr}) > {threshold}",
                        "for": for_duration,
                        "labels": {
                            "severity": "critical",
                            "team": "otterworks",
                            "affected_service": "search-service",
                        },
                    }
                ],
            }
        ]
    }

    expected_firing = [
        {
            "exp_labels": {
                "severity": "critical",
                "team": "otterworks",
                "affected_service": "search-service",
            }
        }
    ]

    prom_test_doc = {
        "rule_files": ["rules.yml"],
        "evaluation_interval": "30s",
        "tests": [
            # 1. Autocomplete 5xx > 5% (10% 500s) -> FIRES after 1m
            {
                "interval": "30s",
                "input_series": [
                    {
                        "series": 'search_service_requests_total{job="search-service",method="GET",endpoint="/api/v1/search/suggest",status="200"}',
                        "values": "0+9x10",
                    },
                    {
                        "series": 'search_service_requests_total{job="search-service",method="GET",endpoint="/api/v1/search/suggest",status="500"}',
                        "values": "0+1x10",
                    },
                ],
                "alert_rule_test": [
                    {
                        "eval_time": "3m",
                        "alertname": "SearchSuggestHighErrorRate",
                        "exp_alerts": expected_firing,
                    }
                ],
            },
            # 2. Autocomplete 5xx > 5% even with heavy healthy full-text search traffic -> FIRES
            {
                "interval": "30s",
                "input_series": [
                    {
                        "series": 'search_service_requests_total{job="search-service",method="GET",endpoint="/api/v1/search/suggest",status="200"}',
                        "values": "0+8x10",
                    },
                    {
                        "series": 'search_service_requests_total{job="search-service",method="GET",endpoint="/api/v1/search/suggest",status="500"}',
                        "values": "0+2x10",
                    },
                    {
                        "series": 'search_service_requests_total{job="search-service",method="GET",endpoint="/api/v1/search/",status="200"}',
                        "values": "0+500x10",
                    },
                ],
                "alert_rule_test": [
                    {
                        "eval_time": "3m",
                        "alertname": "SearchSuggestHighErrorRate",
                        "exp_alerts": expected_firing,
                    }
                ],
            },
            # 3. Unrelated full-text search `/` 100% 500s while autocomplete is healthy -> QUIET
            {
                "interval": "30s",
                "input_series": [
                    {
                        "series": 'search_service_requests_total{job="search-service",method="GET",endpoint="/api/v1/search/suggest",status="200"}',
                        "values": "0+10x10",
                    },
                    {
                        "series": 'search_service_requests_total{job="search-service",method="GET",endpoint="/api/v1/search/",status="500"}',
                        "values": "0+50x10",
                    },
                ],
                "alert_rule_test": [
                    {
                        "eval_time": "3m",
                        "alertname": "SearchSuggestHighErrorRate",
                        "exp_alerts": [],
                    }
                ],
            },
            # 4. Multiple unrelated search endpoints (/advanced, /analytics, /index/document, /health/ready) failing with 5xx
            #    while autocomplete has 0 new 500s (existing flat 500 counter) and healthy 200s -> QUIET
            {
                "interval": "30s",
                "input_series": [
                    {
                        "series": 'search_service_requests_total{job="search-service",method="GET",endpoint="/api/v1/search/suggest",status="200"}',
                        "values": "0+20x10",
                    },
                    {
                        "series": 'search_service_requests_total{job="search-service",method="GET",endpoint="/api/v1/search/suggest",status="500"}',
                        "values": "5+0x10",
                    },
                    {
                        "series": 'search_service_requests_total{job="search-service",method="POST",endpoint="/api/v1/search/advanced",status="500"}',
                        "values": "0+30x10",
                    },
                    {
                        "series": 'search_service_requests_total{job="search-service",method="GET",endpoint="/api/v1/search/analytics",status="500"}',
                        "values": "0+15x10",
                    },
                    {
                        "series": 'search_service_requests_total{job="search-service",method="POST",endpoint="/api/v1/search/index/document",status="500"}',
                        "values": "0+25x10",
                    },
                    {
                        "series": 'search_service_requests_total{job="search-service",method="GET",endpoint="/health/ready",status="503"}',
                        "values": "0+10x10",
                    },
                ],
                "alert_rule_test": [
                    {
                        "eval_time": "3m",
                        "alertname": "SearchSuggestHighErrorRate",
                        "exp_alerts": [],
                    }
                ],
            },
            # 5. Unrelated search 500s with zero autocomplete traffic -> QUIET
            {
                "interval": "30s",
                "input_series": [
                    {
                        "series": 'search_service_requests_total{job="search-service",method="GET",endpoint="/api/v1/search/",status="500"}',
                        "values": "0+40x10",
                    },
                ],
                "alert_rule_test": [
                    {
                        "eval_time": "3m",
                        "alertname": "SearchSuggestHighErrorRate",
                        "exp_alerts": [],
                    }
                ],
            },
            # 6. Autocomplete 5xx below threshold (4% <= 5%) -> QUIET
            {
                "interval": "30s",
                "input_series": [
                    {
                        "series": 'search_service_requests_total{job="search-service",method="GET",endpoint="/api/v1/search/suggest",status="200"}',
                        "values": "0+96x10",
                    },
                    {
                        "series": 'search_service_requests_total{job="search-service",method="GET",endpoint="/api/v1/search/suggest",status="500"}',
                        "values": "0+4x10",
                    },
                ],
                "alert_rule_test": [
                    {
                        "eval_time": "3m",
                        "alertname": "SearchSuggestHighErrorRate",
                        "exp_alerts": [],
                    }
                ],
            },
            # 7. Different job returning 500 on /api/v1/search/suggest -> QUIET
            {
                "interval": "30s",
                "input_series": [
                    {
                        "series": 'search_service_requests_total{job="other-service",method="GET",endpoint="/api/v1/search/suggest",status="500"}',
                        "values": "0+20x10",
                    },
                ],
                "alert_rule_test": [
                    {
                        "eval_time": "3m",
                        "alertname": "SearchSuggestHighErrorRate",
                        "exp_alerts": [],
                    }
                ],
            },
        ],
    }

    with tempfile.TemporaryDirectory() as tmp:
        workdir = pathlib.Path(tmp)
        workdir.chmod(0o755)
        rules_file = workdir / "rules.yml"
        rules_file.write_text(yaml.safe_dump(prom_rule_doc, sort_keys=False), encoding="utf-8")
        rules_file.chmod(0o644)
        test_file = workdir / "alert_test.yml"
        test_file.write_text(yaml.safe_dump(prom_test_doc, sort_keys=False), encoding="utf-8")
        test_file.chmod(0o644)
        result = _run_promtool(workdir, test_file)
        assert result.returncode == 0, f"promtool failed:\nSTDOUT:\n{result.stdout}\nSTDERR:\n{result.stderr}"


if __name__ == "__main__":
    test_dashboard_panels_match_suggest_scope()
    test_search_suggest_alert_scoping_with_promtool()
    print("All SearchSuggestHighErrorRate alert scoping checks passed.")
    sys.exit(0)
