#!/usr/bin/env bash
# Run the local SSH arcade against its deployed Worker and D1.
set -euo pipefail
cd "$(dirname "$0")/.."
state="$PWD/worker/.wrangler/production"
umask 077
: "${BOREDOM_API_URL:?Set BOREDOM_API_URL to your deployed Worker HTTPS URL}"
[[ $BOREDOM_API_URL == https://* ]] || exit 1
curl -fsS --max-time 10 "$BOREDOM_API_URL/" >/dev/null
for key in identity seed; do
    if [[ ! -s "$state/$key" ]]; then
        openssl rand -hex 32 > "$state/$key"
    fi
done
cd server
go build -o boredom-ssh .
BOREDOM_API_SECRET="$(node -p 'require(process.argv[1]).API_SECRET' "$state/secrets.json")"
BOREDOM_IDENTITY_SECRET="$(<"$state/identity")"
BOREDOM_SEED_SECRET="$(<"$state/seed")"
export BOREDOM_API_SECRET BOREDOM_IDENTITY_SECRET BOREDOM_SEED_SECRET
exec ./boredom-ssh "$@"
