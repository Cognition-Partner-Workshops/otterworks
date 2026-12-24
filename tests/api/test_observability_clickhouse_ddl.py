"""Checks that versioned ClickHouse DDL stays synced with the Helm chart and follows retention policy."""

from pathlib import Path
import re

REPO_ROOT = Path(__file__).resolve().parents[2]
CANONICAL_DDL_DIR = REPO_ROOT / "observability" / "clickhouse"
CHART_DIR = REPO_ROOT / "infrastructure" / "helm" / "observability-baseline"
CHART_DDL_DIR = CHART_DIR / "files" / "clickhouse"

EXPECTED_DDL_FILES = [
    "001_retention_ttls.sql",
    "002_parity_indexes.sql",
    "003_parity_views.sql",
    "004_compliance_log_retention.sql",
    "005_run_log_lookup_indexes.sql",
    "006_metric_name_time_projection.sql",
    "007_otel_traces_span_panel_projection.sql",
    "apply-ddl.sh",
]

COMPLIANCE_MIGRATION = "004_compliance_log_retention.sql"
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


def test_no_other_ddl_or_chart_file_sets_ttl_under_30_days():
    """Enforce the 30-day floor outside the separately checked compliance migration."""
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
        if path.name == COMPLIANCE_MIGRATION:
            continue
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


def test_compliance_ttl_is_limited_to_raw_logs_and_gives_audit_priority():
    sql = (CANONICAL_DDL_DIR / COMPLIANCE_MIGRATION).read_text()
    statements = re.sub(r"(?m)^--.*$", "", sql).split(";")
    assert [" ".join(statement.split()) for statement in statements if statement.strip()] == [
        "ALTER TABLE default.otel_logs MODIFY SETTING ttl_only_drop_parts = 0",
        "ALTER TABLE default.otel_logs MODIFY TTL toDateTime(Timestamp) + toIntervalDay(multiIf("
        " ServiceName = 'audit-service', 400,"
        " SeverityNumber BETWEEN 5 AND 8 OR lowerUTF8(SeverityText) = 'debug', 3, 30 ))",
    ]


def test_apply_ddl_enforces_non_shortening_30d_guard():
    script = (CANONICAL_DDL_DIR / "apply-ddl.sh").read_text()
    assert 'MIN_TTL_DAYS="${MIN_TTL_DAYS:-30}"' in script
    assert "live_ttl_days" in script
    assert "guard_sql_file_ttls" in script
    assert "ensure_min_ttl" in script
    assert "would shorten live TTL" in script
    assert f'"${{file##*/}}" == {COMPLIANCE_MIGRATION} && "${{db}}.${{tbl}}" == default.otel_logs' in script


def test_parity_views_expose_required_attributes():
    sql = (CANONICAL_DDL_DIR / "003_parity_views.sql").read_text()
    for view in ("default.otterworks_logs_v", "default.otterworks_traces_v", "default.otterworks_metrics_v"):
        assert f"CREATE OR REPLACE VIEW {view}" in sql
    for col in ("service_name", "k8s_namespace_name", "k8s_pod_name", "k8s_container_name", "dataset", "trace_id", "span_id"):
        assert f"AS {col}" in sql


def test_run_log_lookup_indexes_cover_both_predicates_and_existing_parts():
    sql = (CANONICAL_DDL_DIR / "005_run_log_lookup_indexes.sql").read_text()
    for index, expression in (
        ("idx_run_id", "LogAttributes['run'] TYPE bloom_filter"),
        ("idx_body_run_substring", "Body TYPE ngrambf_v1"),
    ):
        assert f"ADD INDEX IF NOT EXISTS {index} {expression}" in sql
        assert f"MATERIALIZE INDEX {index}" in sql


def test_metric_window_projection_covers_the_alert_and_existing_parts():
    sql = (CANONICAL_DDL_DIR / "006_metric_name_time_projection.sql").read_text()
    statements = re.sub(r"(?m)^--.*$", "", sql).split(";")
    assert [" ".join(statement.split()) for statement in statements if statement.strip()] == [
        "ALTER TABLE default.otel_metrics_sum ADD PROJECTION IF NOT EXISTS metric_name_time_window ("
        " SELECT MetricName, TimeUnix, ScopeAttributes, ResourceAttributes, Attributes, Flags,"
        " AggregationTemporality, Value ORDER BY (MetricName, TimeUnix) )"
        " WITH SETTINGS (index_granularity = 256)",
        "ALTER TABLE default.otel_metrics_sum MATERIALIZE PROJECTION metric_name_time_window",
    ]


def test_span_panel_projection_covers_latency_and_count_queries_and_existing_parts():
    sql = (CANONICAL_DDL_DIR / "007_otel_traces_span_panel_projection.sql").read_text()
    statements = re.sub(r"(?m)^--.*$", "", sql).split(";")
    assert [" ".join(statement.split()) for statement in statements if statement.strip()] == [
        "ALTER TABLE default.otel_traces ADD PROJECTION IF NOT EXISTS span_panel_service_kind_time ("
        " SELECT Timestamp, ServiceName, SpanKind, ParentSpanId, Duration"
        " ORDER BY ServiceName, SpanKind, Timestamp )",
        "ALTER TABLE default.otel_traces MATERIALIZE PROJECTION span_panel_service_kind_time"
        " SETTINGS mutations_sync = 1",
    ]
