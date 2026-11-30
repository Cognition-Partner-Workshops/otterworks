#!/usr/bin/env bash
# ------------------------------------------------------------------------------
# Run legacy-portal directly on a VM / on-prem host (no containers, no Kubernetes).
#
# This mirrors how the component is deployed today: a plain Spring Boot fat JAR run
# on a host, typically under systemd (see ../deploy/legacy-portal.service). By default
# it uses the embedded H2 database so it runs self-contained on a single VM; point it at
# a real PostgreSQL by exporting SPRING_PROFILES_ACTIVE=postgres and SPRING_DATASOURCE_*.
#
# Usage:
#   ./scripts/run-onprem.sh            # build (if needed) + run with file-backed H2
#   SKIP_BUILD=1 ./scripts/run-onprem.sh
# ------------------------------------------------------------------------------
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
APP_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
JAR="${APP_DIR}/target/legacy-portal.jar"

cd "${APP_DIR}"

if [[ "${SKIP_BUILD:-0}" != "1" || ! -f "${JAR}" ]]; then
  echo "[run-onprem] Building legacy-portal fat JAR..."
  if [[ -x ./mvnw ]]; then
    ./mvnw -B -DskipTests package
  else
    mvn -B -DskipTests package
  fi
fi

echo "[run-onprem] Starting legacy-portal on port ${SERVER_PORT:-8095}..."
umask 077
if [[ -z "${PORTAL_H2_STORE:-}" && "${SPRING_PROFILES_ACTIVE:-}" != postgres ]]; then
  state_dir="${XDG_STATE_HOME:-$HOME/.local/state}/legacy-portal"
  mkdir -p "$state_dir"
  chmod 700 "$state_dir"
  PORTAL_H2_STORE="file:${state_dir}/legacyportal"
fi
export PORTAL_H2_STORE
exec java -jar "${JAR}"
