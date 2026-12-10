#!/usr/bin/env bash
# Idempotently applies versioned ClickHouse DDL files in $DDL_DIR after
# ClickStack's internal OTel collector has created the default.otel_* tables.
#
# Non-shortening TTL guard (except the explicit compliance migration):
#   - Never lowers any other live TTL.
#   - Leaves tables whose live TTL is >= MIN_TTL_DAYS (30) untouched.
#   - Flags (and skips without modifying) any table whose live TTL is < 30 days.
#   - Sets MIN_TTL_DAYS (30) only on tables that currently have no TTL at all.
set -euo pipefail

DDL_DIR="${DDL_DIR:-/etc/clickstack-ddl}"
WAIT_SECONDS="${DDL_WAIT_SECONDS:-180}"
MIN_TTL_DAYS="${MIN_TTL_DAYS:-30}"

if [ "$MIN_TTL_DAYS" -lt 30 ]; then
  echo "apply-ddl: refusing MIN_TTL_DAYS=${MIN_TTL_DAYS} (< 30)" >&2
  exit 1
fi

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

# Table-level TTL expressions used ONLY when a table currently has no TTL.
declare -A DEFAULT_TTL_EXPR=(
  [otel_logs_kv_rollup_15m]="Timestamp"
  [otel_traces]="toDate(Timestamp)"
  [otel_traces_kv_rollup_15m]="Timestamp"
  [hyperdx_sessions]="TimestampTime"
  [otel_metrics_gauge]="toDateTime(TimeUnix)"
  [otel_metrics_sum]="toDateTime(TimeUnix)"
  [otel_metrics_histogram]="toDateTime(TimeUnix)"
  [otel_metrics_exponential_histogram]="toDateTime(TimeUnix)"
  [otel_metrics_summary]="toDateTime(TimeUnix)"
)

# ClickHouse 26.10 system.*_log MergeTree tables that ship unbounded (no TTL)
# and can be safely altered within default max_query_size.
# - system.processors_profile_log already has 30d TTL (left untouched).
# - system.metric_log is unbounded (>600 KB metadata exceeds default
#   max_query_size on ALTER) and is left untouched.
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

# Returns the table-level TTL in whole days for <db>.<table>, or 0 if unbounded.
# Parses only the clause between ENGINE = ... and SETTINGS so column comments
# containing the word "TTL" are never misread.
live_ttl_days() {
  local db="$1"
  local tbl="$2"
  local clause
  clause="$(ch --query "
    SELECT extract(create_table_query, 'ENGINE = [^\\n]*?TTL ([^\\n]+?) SETTINGS')
    FROM system.tables
    WHERE database = '${db}' AND name = '${tbl}'
    LIMIT 1
  " 2>/dev/null || true)"

  if [ -z "$clause" ]; then
    echo 0
    return
  fi

  if [[ "$clause" =~ toIntervalDay\(([0-9]+)\) ]]; then
    echo "${BASH_REMATCH[1]}"
  elif [[ "$clause" =~ toIntervalHour\(([0-9]+)\) ]]; then
    echo $(( BASH_REMATCH[1] / 24 ))
  elif [[ "$clause" =~ toIntervalWeek\(([0-9]+)\) ]]; then
    echo $(( BASH_REMATCH[1] * 7 ))
  elif [[ "$clause" =~ toIntervalMonth\(([0-9]+)\) ]]; then
    echo $(( BASH_REMATCH[1] * 30 ))
  elif [[ "$clause" =~ toIntervalYear\(([0-9]+)\) ]]; then
    echo $(( BASH_REMATCH[1] * 365 ))
  else
    # Unrecognized TTL expression: treat as protected (>= MIN_TTL_DAYS) so we never shorten it.
    echo 999999
  fi
}

# Applies MIN_TTL_DAYS only if <db>.<table> has no live TTL.
# Skips if live TTL >= MIN_TTL_DAYS; warns and skips if 0 < live TTL < MIN_TTL_DAYS.
ensure_min_ttl() {
  local db="$1"
  local tbl="$2"
  local expr="$3"
  local live_days
  live_days="$(live_ttl_days "$db" "$tbl")"

  if [ "$live_days" -ge "$MIN_TTL_DAYS" ]; then
    echo "apply-ddl: ${db}.${tbl} live TTL is ${live_days}d (>= ${MIN_TTL_DAYS}d); leaving untouched"
    return
  fi
  if [ "$live_days" -gt 0 ]; then
    echo "apply-ddl: WARNING: ${db}.${tbl} live TTL is ${live_days}d (< ${MIN_TTL_DAYS}d); refusing to modify silently" >&2
    return
  fi

  echo "apply-ddl: ${db}.${tbl} has no TTL; setting ${MIN_TTL_DAYS}d"
  ch --query "ALTER TABLE ${db}.${tbl} MODIFY TTL ${expr} + toIntervalDay(${MIN_TTL_DAYS})"
}

# Scans a SQL file for any MODIFY TTL statements and rejects any that would
# set a TTL below MIN_TTL_DAYS or shorter than the target table's live TTL,
# except the reviewed audit/debug policy for default.otel_logs.
guard_sql_file_ttls() {
  local file="$1"
  local sql
  sql="$(tr '\n' ' ' < "$file")"
  local rest="$sql"

  while [[ "$rest" =~ ALTER[[:space:]]+TABLE[[:space:]]+([a-zA-Z0-9_]+)\.([a-zA-Z0-9_]+)[[:space:]]+MODIFY[[:space:]]+TTL[[:space:]]+([^;]+) ]]; do
    local db="${BASH_REMATCH[1]}"
    local tbl="${BASH_REMATCH[2]}"
    local ttl_expr="${BASH_REMATCH[3]}"
    local new_days=0
    rest="${rest#*"${BASH_REMATCH[0]}"}"

    if [[ "${file##*/}" == 004_compliance_log_retention.sql && "${db}.${tbl}" == default.otel_logs ]]; then
      continue
    fi

    if [[ "$ttl_expr" =~ toIntervalDay\(([0-9]+)\) ]] || [[ "$ttl_expr" =~ INTERVAL[[:space:]]+([0-9]+)[[:space:]]+DAY ]]; then
      new_days="${BASH_REMATCH[1]}"
    elif [[ "$ttl_expr" =~ toIntervalHour\(([0-9]+)\) ]] || [[ "$ttl_expr" =~ INTERVAL[[:space:]]+([0-9]+)[[:space:]]+HOUR ]]; then
      new_days=$(( BASH_REMATCH[1] / 24 ))
    else
      echo "apply-ddl: refusing unparsed MODIFY TTL in $(basename "$file") on ${db}.${tbl}" >&2
      return 1
    fi

    if [ "$new_days" -lt "$MIN_TTL_DAYS" ]; then
      echo "apply-ddl: refusing $(basename "$file"): MODIFY TTL on ${db}.${tbl} (${new_days}d) is below ${MIN_TTL_DAYS}d" >&2
      return 1
    fi

    local live_days
    live_days="$(live_ttl_days "$db" "$tbl")"
    if [ "$live_days" -gt 0 ] && [ "$new_days" -lt "$live_days" ]; then
      echo "apply-ddl: refusing $(basename "$file"): MODIFY TTL on ${db}.${tbl} (${new_days}d) would shorten live TTL (${live_days}d)" >&2
      return 1
    fi

  done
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

# 4. Apply versioned *.sql files in lexicographic order (with non-shortening TTL guard).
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
  guard_sql_file_ttls "$file"
  echo "apply-ddl: applying ${version} (${checksum:0:12})"
  ch --multiquery < "$file"
  ch --query "INSERT INTO default.otterworks_schema_migrations (version, checksum) VALUES ('${version}', '${checksum}')"
done

# 5. Keep the 30d fallback for telemetry tables outside the log policy.
for tbl in "${REQUIRED_TABLES[@]}"; do
  if [[ "$tbl" != otel_logs ]]; then
    ensure_min_ttl "default" "$tbl" "${DEFAULT_TTL_EXPR[$tbl]}"
  fi
done

# 6. Bound existing unbounded system.*_log MergeTree tables at 30 days (complements config.d XML).
for tbl in "${SYSTEM_LOG_TABLES[@]}"; do
  exists="$(ch --query "SELECT count() FROM system.tables WHERE database = 'system' AND name = '${tbl}' AND engine = 'MergeTree'" || echo 0)"
  if [ "$exists" = "1" ]; then
    ensure_min_ttl "system" "$tbl" "event_date"
  fi
done

echo "apply-ddl: complete"
