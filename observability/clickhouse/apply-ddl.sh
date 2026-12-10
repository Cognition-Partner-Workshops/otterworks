#!/usr/bin/env bash
# Idempotently applies versioned ClickHouse DDL files in $DDL_DIR after
# ClickStack's internal OTel collector has created the default.otel_* tables.
set -euo pipefail

DDL_DIR="${DDL_DIR:-/etc/clickstack-ddl}"
WAIT_SECONDS="${DDL_WAIT_SECONDS:-180}"
SYSTEM_LOG_TTL_DAYS="${SYSTEM_LOG_TTL_DAYS:-7}"

REQUIRED_TABLES=(
  otel_logs
  otel_logs_kv_rollup_15m
  otel_traces
  otel_traces_kv_rollup_15m
  hyperdx_sessions
  otel_metrics_gauge
  otel_metrics_sum
  otel_metrics_histogram
  otel_metrics_exponential_histogram
  otel_metrics_summary
)

# ClickHouse 26.10 system.*_log tables that ship without a TTL by default.
# (system.metric_log and system.processors_profile_log already carry server-managed
# TTLs, and system.metric_log's >600 KB metadata exceeds default max_query_size on ALTER.)
SYSTEM_LOG_TABLES=(
  asynchronous_metric_log
  part_log
  query_log
  query_views_log
  trace_log
)

ch() {
  clickhouse-client "$@"
}

deadline=$((SECONDS + WAIT_SECONDS))

# 1. Wait for ClickHouse server.
while ! ch --query "SELECT 1" >/dev/null 2>&1; do
  if [ "$SECONDS" -ge "$deadline" ]; then
    echo "apply-ddl: timed out waiting for ClickHouse" >&2
    exit 1
  fi
  sleep 2
done

# 2. Wait for ClickStack 2.48's internal collector to create all base tables.
required_csv=$(printf "'%s'," "${REQUIRED_TABLES[@]}")
required_csv="${required_csv%,}"
expected_count="${#REQUIRED_TABLES[@]}"

while true; do
  present=$(ch --query "SELECT count() FROM system.tables WHERE database = 'default' AND name IN (${required_csv})" 2>/dev/null || echo 0)
  if [ "$present" = "$expected_count" ]; then
    break
  fi
  if [ "$SECONDS" -ge "$deadline" ]; then
    echo "apply-ddl: timed out waiting for ClickStack tables (${present}/${expected_count} present)" >&2
    exit 1
  fi
  sleep 2
done

# 3. Ensure migration ledger exists.
ch --query "
CREATE TABLE IF NOT EXISTS default.otterworks_schema_migrations (
    version String,
    checksum String,
    applied_at DateTime DEFAULT now()
) ENGINE = ReplacingMergeTree(applied_at)
ORDER BY version
"

# 4. Apply versioned *.sql files in lexicographic order.
shopt -s nullglob
sql_files=("${DDL_DIR}"/[0-9][0-9][0-9]_*.sql)
shopt -u nullglob

for file in "${sql_files[@]}"; do
  version="$(basename "$file")"
  checksum="$(sha256sum "$file" | awk '{print $1}')"
  recorded="$(ch --query "SELECT checksum FROM default.otterworks_schema_migrations FINAL WHERE version = '${version}' LIMIT 1" || true)"
  if [ "$recorded" = "$checksum" ]; then
    echo "apply-ddl: ${version} already applied (${checksum:0:12})"
    continue
  fi
  echo "apply-ddl: applying ${version} (${checksum:0:12})"
  ch --multiquery < "$file"
  ch --query "INSERT INTO default.otterworks_schema_migrations (version, checksum) VALUES ('${version}', '${checksum}')"
done

# 5. Bound any existing ClickHouse system.*_log MergeTree tables (complements config.d XML).
for tbl in "${SYSTEM_LOG_TABLES[@]}"; do
  exists="$(ch --query "SELECT count() FROM system.tables WHERE database = 'system' AND name = '${tbl}' AND engine LIKE '%MergeTree%'" || echo 0)"
  if [ "$exists" = "1" ]; then
    ch --query "ALTER TABLE system.${tbl} MODIFY TTL event_date + toIntervalDay(${SYSTEM_LOG_TTL_DAYS})"
  fi
done

echo "apply-ddl: complete"
