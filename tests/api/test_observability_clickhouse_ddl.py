"""Checks that versioned ClickHouse DDL stays synced with the Helm chart and never sets a TTL under 30 days."""

from pathlib import Path
import re
import shutil
import subprocess
from xml.etree import ElementTree

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
CANONICAL_DDL_DIR = REPO_ROOT / "observability" / "clickhouse"
CHART_DIR = REPO_ROOT / "infrastructure" / "helm" / "observability-baseline"
CHART_DDL_DIR = CHART_DIR / "files" / "clickhouse"

EXPECTED_DDL_FILES = [
    "001_retention_ttls.sql",
    "002_parity_indexes.sql",
    "003_parity_views.sql",
    "apply-ddl.sh",
]

MIN_CLICKHOUSE_TTL_DAYS = 30


def test_chart_ddl_files_match_canonical_copy():
    canonical = sorted(p.name for p in CANONICAL_DDL_DIR.iterdir() if p.suffix in {".sql", ".sh"})
    chart = sorted(p.name for p in CHART_DDL_DIR.iterdir() if p.suffix in {".sql", ".sh"})
    assert canonical == EXPECTED_DDL_FILES
    assert chart == canonical
    for name in canonical:
        assert (CHART_DDL_DIR / name).read_bytes() == (CANONICAL_DDL_DIR / name).read_bytes(), (
            f"Chart copy of {name} drifted from observability/clickhouse/{name}"
        )


def test_no_ddl_or_chart_file_sets_ttl_under_30_days():
    """Enforces the non-shortening 30-day floor across all ClickHouse DDL and chart templates."""
    files_to_check = [
        *sorted(CANONICAL_DDL_DIR.glob("*.sql")),
        *sorted(CHART_DDL_DIR.glob("*.sql")),
        CHART_DIR / "templates" / "clickhouse-schema.yaml",
    ]
    day_pattern = re.compile(
        r"(?:toIntervalDay\(\s*(\d+)\s*\)|INTERVAL\s+(\d+)\s+DAY)",
        re.IGNORECASE,
    )
    hour_pattern = re.compile(
        r"(?:toIntervalHour\(\s*(\d+)\s*\)|INTERVAL\s+(\d+)\s+HOUR)",
        re.IGNORECASE,
    )

    for path in files_to_check:
        text = path.read_text()
        for match in day_pattern.finditer(text):
            days = int(match.group(1) or match.group(2))
            assert days >= MIN_CLICKHOUSE_TTL_DAYS, (
                f"{path.relative_to(REPO_ROOT)} sets a {days}-day TTL (< {MIN_CLICKHOUSE_TTL_DAYS}d)"
            )
        for match in hour_pattern.finditer(text):
            hours = int(match.group(1) or match.group(2))
            assert hours >= MIN_CLICKHOUSE_TTL_DAYS * 24, (
                f"{path.relative_to(REPO_ROOT)} sets a {hours}-hour TTL (< {MIN_CLICKHOUSE_TTL_DAYS * 24}h)"
            )


@pytest.mark.parametrize("render_chart", [False, True], ids=["template", "rendered"])
def test_metric_log_has_bounded_ttl(render_chart):
    template = "templates/clickhouse-schema.yaml"
    if render_chart:
        helm = shutil.which("helm")
        if helm is None:
            pytest.skip("Helm is required to check rendered ClickHouse config")
        config = subprocess.run(
            [
                helm, "template", "observability-baseline", str(CHART_DIR),
                "--namespace", "otterworks-clickhouse", "--show-only", template,
            ],
            check=True, capture_output=True, text=True,
        ).stdout
    else:
        config = (CHART_DIR / template).read_text()

    xml = re.search(r"(?m)^  otterworks-system-log-ttl\.xml: \|\n((?:^    .+\n?)+)", config)
    assert xml is not None, "Missing ClickHouse system-log configuration"
    system_logs = ElementTree.fromstring(xml.group(1).strip())
    assert system_logs.tag == "clickhouse"
    assert system_logs.findtext("metric_log/ttl") == "event_date + INTERVAL 30 DAY DELETE"


def test_apply_ddl_enforces_non_shortening_30d_guard():
    script = (CANONICAL_DDL_DIR / "apply-ddl.sh").read_text()
    assert 'MIN_TTL_DAYS="${MIN_TTL_DAYS:-30}"' in script
    assert "live_ttl_days" in script
    assert "guard_sql_file_ttls" in script
    assert "ensure_min_ttl" in script
    assert "would shorten live TTL" in script


def test_parity_views_expose_required_attributes():
    sql = (CANONICAL_DDL_DIR / "003_parity_views.sql").read_text()
    for view in ("default.otterworks_logs_v", "default.otterworks_traces_v", "default.otterworks_metrics_v"):
        assert f"CREATE OR REPLACE VIEW {view}" in sql
    for col in ("service_name", "k8s_namespace_name", "k8s_pod_name", "k8s_container_name", "dataset", "trace_id", "span_id"):
        assert f"AS {col}" in sql
