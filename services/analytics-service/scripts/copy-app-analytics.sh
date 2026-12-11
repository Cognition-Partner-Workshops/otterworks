#!/usr/bin/env bash
set -euo pipefail

root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
exec 9>"${XDG_RUNTIME_DIR:-$HOME}/otterworks-app-analytics-copy.lock"
flock -n 9

pg() {
    # shellcheck disable=SC2016
    k3s kubectl -n otterworks-platform exec postgres-0 -- sh -ec '
        export PGPASSWORD="$POSTGRES_PASSWORD"
        export PGOPTIONS="-c default_transaction_read_only=on -c statement_timeout=300000"
        exec psql -X -q -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d otterworks_clickhouse -c "$1"
    ' sh "$1"
}

ch() {
    k3s kubectl -n otterworks-clickhouse exec -i deployment/clickstack -- \
        clickhouse-client --database app_analytics --max_threads 2 "$@"
}

stage() {
    local target=$1 select=$2
    pg "COPY ($select) TO STDOUT WITH (FORMAT CSV, NULL '\\N')" |
        ch --query "INSERT INTO app_analytics.${target} FORMAT CSV"
}

k3s kubectl -n otterworks-clickhouse exec -i deployment/clickstack -- \
    clickhouse-client --query "DROP TABLE IF EXISTS app_analytics.analytics_events_incoming_native"
k3s kubectl -n otterworks-clickhouse exec -i deployment/clickstack -- \
    clickhouse-client --multiquery < "$root/src/main/resources/clickhouse/schema.sql"

for table in users documents; do
    ch --query "CREATE TABLE IF NOT EXISTS app_analytics.${table}_incoming AS app_analytics.${table}"
    ch --query "TRUNCATE TABLE app_analytics.${table}_incoming"
done
stage users_incoming "SELECT id, created_at FROM public.users"
stage documents_incoming "SELECT id, content_type, created_at FROM public.documents"
stage analytics_events_incoming_native "SELECT id, event_id, event_type, user_id, resource_id, resource_type, metadata, occurred_at FROM analytics.analytics_events"

for table in users documents; do
    ch --query "EXCHANGE TABLES app_analytics.${table} AND app_analytics.${table}_incoming"
    ch --query "TRUNCATE TABLE app_analytics.${table}_incoming"
done
ch --query "EXCHANGE TABLES app_analytics.analytics_events AND app_analytics.analytics_events_incoming_native"
ch --query "DROP TABLE app_analytics.analytics_events_incoming_native"
