#!/usr/bin/env bash
# Local parity for the Python feedback handler against the Java portal, both stores seeded from one seed.sql.
#   RUN_TOKEN=<token> LP_SEED_FILE=<seed.sql> REQUESTS=<requests.json> CHECKSUMS=<SHA256SUMS> local-parity.sh up|replay|down
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "${HERE}/../../../.." && pwd)"
: "${RUN_TOKEN:?}" "${LP_SEED_FILE:?}"
export RUN_TOKEN LP_SEED_FILE LP_JAVA_PORT="${LP_JAVA_PORT:-18095}" LP_LAMBDA_PORT="${LP_LAMBDA_PORT:-18096}"
dc() { docker compose -p "lp_${RUN_TOKEN,,}" -f "${ROOT}/services/legacy-portal-lambda/local/docker-compose.yml" \
  -f "${HERE}/docker-compose.feedback.yml" "$@"; }
wait_for() { for _ in $(seq 1 120); do "$@" >/dev/null 2>&1 && return 0; sleep 2; done; echo "timeout: $*" >&2; exit 2; }

case "${1:?up|replay|down}" in
  up)
    dc up -d --build --wait java-db lambda-db
    dc exec -T lambda-db psql -U legacyportal -d legacyportal -v ON_ERROR_STOP=1 -q -f /docker-entrypoint-initdb.d/zz-dataapi-role.sql
    dc run --rm --no-deps -T certs
    dc up -d --build dataapi java fn-feedback
    dc up -d --build --no-deps gateway
    dc restart dataapi
    wait_for dc exec -T dataapi python3 /app/readiness.py
    wait_for curl -fsS "http://127.0.0.1:${LP_JAVA_PORT}/health"
    wait_for curl -fsS "http://127.0.0.1:${LP_LAMBDA_PORT}/health"
    ;;
  replay)
    python3 "${ROOT}/services/legacy-portal/parity/live_parity.py" \
      --java-base "http://127.0.0.1:${LP_JAVA_PORT}" --lambda-base "http://127.0.0.1:${LP_LAMBDA_PORT}" \
      --reset-cmd "python3 ${HERE}/store.py reset" --state-cmd "python3 ${HERE}/store.py state {store}" \
      --requests "${REQUESTS:?}" --checksums "${CHECKSUMS:?}" --java-capture none \
      --fixture-file "${LP_SEED_FILE}" --run-token "$RUN_TOKEN" --stage full --context feedback \
      --out "${OUT:-${ROOT}/services/legacy-portal/parity/out-local-feedback}"
    ;;
  down) "${ROOT}/scripts/lp-local.sh" down ;;
esac
