#!/usr/bin/env bash
# Run the complete ranked arcade on loopback, with persistent local D1 state.
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ ! -x worker/node_modules/.bin/wrangler ]]; then
    echo "Run npm ci --prefix worker first." >&2
    exit 1
fi
python3 - <<'PY'
import socket
for port in (2222, 8787):
    try:
        with socket.create_server(("127.0.0.1", port)):
            pass
    except OSError as e:
        raise SystemExit(f"Cannot use localhost:{port}: {e}")
PY
./install.sh --build
(cd server && go build -o boredom-ssh .)

umask 077
cd worker
state="$PWD/.wrangler/arcade"
mkdir -p "$state"
for key in identity seed api; do
    if [[ ! -s "$state/$key" ]]; then
        python3 -c 'import secrets; print(secrets.token_hex(32))' > "$state/$key"
    fi
done
printf 'API_SECRET=%s\n' "$(<"$state/api")" > "$state/worker.env"
export WRANGLER_SEND_METRICS=false WRANGLER_HIDE_BANNER=true
wrangler=./node_modules/.bin/wrangler
"$wrangler" d1 migrations apply boredom --local --force
worker_pid=
server_pid=
cleanup() {
    if [[ -n $server_pid ]]; then kill "$server_pid" 2>/dev/null || :; fi
    if [[ -n $worker_pid ]]; then kill "$worker_pid" 2>/dev/null || :; fi
    wait || :
}
trap cleanup EXIT
trap 'exit 130' INT TERM
"$wrangler" dev --local --ip 127.0.0.1 --port 8787 --env-file "$state/worker.env" \
    --var SSH_HOST:localhost --var SSH_PORT:2222 \
    --log-level warn --show-interactive-dev-session=false &
worker_pid=$!
for _ in {1..100}; do
    kill -0 "$worker_pid"
    if curl -s --max-time 1 http://127.0.0.1:8787/v1/session >/dev/null; then break; fi
    sleep 0.1
done
if [[ $(curl -sS --max-time 2 -o /dev/null -w '%{http_code}' http://127.0.0.1:8787/v1/session) != 401 ]]; then
    echo "The local Worker did not start with a protected API." >&2
    exit 1
fi
cd ../server
export BOREDOM_API_URL=http://127.0.0.1:8787
BOREDOM_API_SECRET="$(<"$state/api")"
BOREDOM_IDENTITY_SECRET="$(<"$state/identity")"
BOREDOM_SEED_SECRET="$(<"$state/seed")"
export BOREDOM_API_SECRET BOREDOM_IDENTITY_SECRET BOREDOM_SEED_SECRET
./boredom-ssh &
server_pid=$!
echo 'Play with ssh -p 2222 localhost  ·  Rankings at http://127.0.0.1:8787/'
wait -n "$server_pid" "$worker_pid"
