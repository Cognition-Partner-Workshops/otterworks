#!/usr/bin/env bash
# Real OtterWorks client app twice: :3101 reads billing from Oracle (:5101), :3102 from Atlas (:5102),
# each through its own api-gateway. Run `make booth-up` first.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
STATE="${BOOTH_STATE:-$HOME/.booth}"
LOGS="$STATE/logs"
mkdir -p "$LOGS" "$STATE/bin"
bindHost="${BOOTH_BIND:-127.0.0.1}"
PY="${BOOTH_VENV:-$HOME/venvs/billing}/bin/python"
NODE_BIN="${BOOTH_NODE_BIN:-$(ls -d "$HOME"/.nvm/versions/node/v22*/bin 2>/dev/null | tail -1 || true)}"
export PATH="${NODE_BIN:+$NODE_BIN:}/usr/local/go/bin:$PATH"
# Where the billing services from `make booth-up` listen; a wildcard bind is reachable on loopback.
billingHost="$bindHost"
[[ "$billingHost" == "0.0.0.0" ]] && billingHost=127.0.0.1

[[ -s "$STATE/jwt_secret" ]] || (umask 077; head -c 32 /dev/urandom | base64 > "$STATE/jwt_secret")
JWT_SECRET="$(cat "$STATE/jwt_secret")"

(cd "$ROOT/services/api-gateway" && go build -o "$STATE/bin/api-gateway" ./cmd/server)
(cd "$ROOT/frontend/client-app" && { [[ -d node_modules ]] || npm ci --no-audit --no-fund; } && VITE_ENABLE_BILLING=true npx vite build >/dev/null)

stopPort() { pkill -f -- "--port $1( |$)" 2>/dev/null || true; pkill -f "PORT=$1 " 2>/dev/null || true; }
for port in 8180 3101 3102; do stopPort "$port"; done
pkill -f "$STATE/bin/api-gateway" 2>/dev/null || true
sleep 1

JWT_SECRET="$JWT_SECRET" nohup "$PY" "$ROOT/scripts/booth/otterworks_booth.py" auth --port 8180 >"$LOGS/auth.log" 2>&1 &
for pair in "8101 5101" "8102 5102"; do
  set -- $pair
  BIND_HOST=127.0.0.1 PORT=$1 JWT_SECRET="$JWT_SECRET" LEGACY_BILLING_URL="http://$billingHost:$2" AUTH_SERVICE_URL=http://127.0.0.1:8180 \
    nohup "$STATE/bin/api-gateway" >"$LOGS/gateway-$1.log" 2>&1 &
done
for pair in "3101 8101 Oracle" "3102 8102 MongoDB_Atlas"; do
  set -- $pair
  nohup "$PY" "$ROOT/scripts/booth/otterworks_booth.py" serve --bind "$bindHost" --port "$1" \
    --dist "$ROOT/frontend/client-app/dist" --gateway "http://127.0.0.1:$2" --label "${3//_/ }" >"$LOGS/ui-$1.log" 2>&1 &
done
sleep 3
for port in 3101 3102; do
  echo "port $port: $(curl -s -o /dev/null -w '%{http_code}' "http://localhost:$port/")"
done
echo "OtterWorks on Oracle http://localhost:3101  |  OtterWorks on Atlas http://localhost:3102"
