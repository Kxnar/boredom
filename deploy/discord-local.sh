#!/usr/bin/env bash
# The development bot connects outbound. It does not expose the local ports.
set -euo pipefail
cd "$(dirname "$0")/.."
state=worker/.wrangler/arcade
if [[ ${1:-} == --activity ]]; then
    if [[ ! -x activity/node_modules/.bin/esbuild ]]; then
        npm ci --prefix activity
    fi
    npm run build --prefix activity
    if [[ -z ${DISCORD_CLIENT_SECRET:-} ]]; then
        read -rsp 'Discord OAuth2 client secret (hidden): ' DISCORD_CLIENT_SECRET
        echo
    fi
    [[ -n $DISCORD_CLIENT_SECRET ]] || { echo 'Missing OAuth2 client secret.' >&2; exit 1; }
    export DISCORD_CLIENT_SECRET
elif [[ $# != 0 ]]; then
    echo "Usage: $0 [--activity]" >&2
    exit 2
fi
if [[ ! -x discord_bot/.venv/bin/python ]]; then
    echo "Install the bot's virtual environment first. See deploy/README.md." >&2
    exit 1
fi
if [[ ! -s "$state/api" ]] || ! curl -fsS --max-time 3 http://127.0.0.1:8787/ >/dev/null; then
    echo 'Start ./deploy/local.sh in another terminal first.' >&2
    exit 1
fi
if [[ -z ${DISCORD_GUILD_ID:-} ]]; then
    read -rp 'Discord server ID: ' DISCORD_GUILD_ID
fi
if [[ ! $DISCORD_GUILD_ID =~ ^[0-9]{15,21}$ ]]; then
    echo 'Expected a numeric Discord server ID.' >&2
    exit 1
fi
if [[ -z ${DISCORD_BOT_TOKEN:-} ]]; then
    read -rsp 'Discord bot token (hidden): ' DISCORD_BOT_TOKEN
    echo
fi
export DISCORD_GUILD_ID DISCORD_BOT_TOKEN
export BOREDOM_API_URL=http://127.0.0.1:8787
BOREDOM_API_SECRET="$(<"$state/api")"
BOREDOM_IDENTITY_SECRET="$(<"$state/identity")"
BOREDOM_SEED_SECRET="$(<"$state/seed")"
export BOREDOM_API_SECRET BOREDOM_IDENTITY_SECRET BOREDOM_SEED_SECRET
exec discord_bot/.venv/bin/python -m discord_bot
