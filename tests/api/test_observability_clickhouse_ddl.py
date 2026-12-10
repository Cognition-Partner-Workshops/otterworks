"""Checks that versioned ClickHouse DDL stays synced with the Helm chart and covers all ClickStack 2.48 tables."""

from pathlib import Path
import re

REPO_ROOT = Path(__file__).resolve().parents[2]
CANONICAL_DDL_DIR = REPO_ROOT / "observability" / "clickhouse"
CHART_DDL_DIR = (
    REPO_ROOT
    / "infrastructure"
    / "helm"
    / "observability-baseline"
    / "files"
    / "clickhouse"
)

EXPECTED_DDL_FILES = [
    "001_retention_ttls.sql",
    "002_parity_indexes.sql",
    "003_parity_views.sql",
    "apply-ddl.sh",
]

REQUIRED_TTL_TABLES = [
    "default.otel_logs",
    "default.otel_logs_kv_rollup_15m",
    "default.otel_traces",
    "default.otel_traces_kv_rollup_15m",
    "default.hyperdx_sessions",
    "default.otel_metrics_gauge",
    "default.otel_metrics_sum",
    "default.otel_metrics_histogram",
    "default.otel_metrics_exponential_histogram",
    "default.otel_metrics_summary",
]


def test_chart_ddl_files_match_canonical_copy():
    canonical = sorted(p.name for p in CANONICAL_DDL_DIR.iterdir() if p.suffix in {".sql", ".sh"})
    chart = sorted(p.name for p in CHART_DDL_DIR.iterdir() if p.suffix in {".sql", ".sh"})
    assert canonical == EXPECTED_DDL_FILES
    assert chart == canonical
    for name in canonical:
        assert (CHART_DDL_DIR / name).read_bytes() == (CANONICAL_DDL_DIR / name).read_bytes(), (
            f"Chart copy of {name} drifted from observability/clickhouse/{name}"
        )


def test_retention_ttls_meet_or_exceed_legacy_retention():
    sql = (CANONICAL_DDL_DIR / "001_retention_ttls.sql").read_text()
    for table in REQUIRED_TTL_TABLES:
        match = re.search(
            rf"ALTER\s+TABLE\s+{re.escape(table)}\s+MODIFY\s+TTL\s+.*?toIntervalDay\((\d+)\)",
            sql,
            re.IGNORECASE | re.DOTALL,
        )
        assert match is not None, f"Missing MODIFY TTL for {table}"
        days = int(match.group(1))
        # Must be >= legacy retention (Loki 240h = 10d, Prometheus 3d, Jaeger in-memory).
        assert days >= 10, f"TTL for {table} ({days}d) is shorter than Loki 240h (10d)"


def test_parity_views_expose_required_attributes():
    sql = (CANONICAL_DDL_DIR / "003_parity_views.sql").read_text()
    for view in ("default.otterworks_logs_v", "default.otterworks_traces_v", "default.otterworks_metrics_v"):
        assert f"CREATE OR REPLACE VIEW {view}" in sql
    for col in ("service_name", "k8s_namespace_name", "k8s_pod_name", "k8s_container_name", "dataset", "trace_id", "span_id"):
        assert f"AS {col}" in sql
