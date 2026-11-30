#!/usr/bin/env bash
# Booth: the same legacy-billing app twice, side by side.
#   :5101  BILLING_BACKEND=oracle  -> Oracle OW_BILLING (EC2 ow-tp-oracle-booth, or local Free on 52521)
#   :5102  BILLING_BACKEND=mongo   -> MongoDB Atlas ow_tp_mmp_live
# Both read-only. Credentials come from env by name only:
#   BOOTH_ORACLE_HOST/PORT/USER, BOOTH_ORACLE_PASSWORD_FILE (or ORACLE_PASSWORD), OW_TP_MMP_TARGET_URI.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
APP="$ROOT/services/legacy-billing/app"
PY_BIN="${BOOTH_VENV:-$HOME/venvs/billing}/bin"
LOGS="${BOOTH_LOGS:-$HOME/.booth/logs}"
mkdir -p "$LOGS"

if [[ ! -x "$PY_BIN/gunicorn" ]]; then
  venv="$(dirname "$PY_BIN")"
  uv venv -q --python 3.12 "$venv"
  uv pip install -q --python "$venv/bin/python" -r "$APP/requirements.txt"
fi

: "${OW_TP_MMP_TARGET_URI:?set OW_TP_MMP_TARGET_URI (Atlas URI for ow_tp_mmp_live)}"
oracleHost="${BOOTH_ORACLE_HOST:-localhost}"
bindHost="${BOOTH_BIND:-127.0.0.1}"
oraclePort="${BOOTH_ORACLE_PORT:-52521}"
oracleUser="${BOOTH_ORACLE_USER:-ow_billing}"
if [[ -n "${BOOTH_ORACLE_PASSWORD_FILE:-}" ]]; then
  oraclePassword="$(cat "$BOOTH_ORACLE_PASSWORD_FILE")"
else
  oraclePassword="${ORACLE_PASSWORD:-ow_billing}"
fi

stop() { pkill -f "gunicorn --bind [^ ]*:$1 " 2>/dev/null || true; }
stop 5101; stop 5102; sleep 1

cd "$APP"
BILLING_BACKEND=oracle BILLING_READONLY=1 ORACLE_HOST="$oracleHost" ORACLE_PORT="$oraclePort" \
  ORACLE_USER="$oracleUser" ORACLE_PASSWORD="$oraclePassword" \
  nohup "$PY_BIN/gunicorn" --bind "$bindHost:5101" --workers 2 --timeout 60 app:app >"$LOGS/oracle.log" 2>&1 &
BILLING_BACKEND=mongo BILLING_READONLY=1 BILLING_MONGO_URI="$OW_TP_MMP_TARGET_URI" BILLING_MONGO_DB=ow_tp_mmp_live \
  nohup "$PY_BIN/gunicorn" --bind "$bindHost:5102" --workers 2 --timeout 60 app:app >"$LOGS/mongo.log" 2>&1 &

for port in 5101 5102; do
  for _ in $(seq 1 30); do
    curl -fsS -o /dev/null "http://localhost:$port/health" && break
    sleep 1
  done
  echo "port $port: $(curl -s -o /dev/null -w '%{http_code}' "http://localhost:$port/health")"
done
echo "Oracle app http://localhost:5101  |  Atlas app http://localhost:5102"
