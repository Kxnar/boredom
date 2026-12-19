#!/usr/bin/env bash
# Provision a separate D1 database on first deploy. Local scores stay local.
set -euo pipefail
cd "$(dirname "$0")/../worker"
umask 077
wrangler=./node_modules/.bin/wrangler
config=wrangler.production.json
secrets=.wrangler/production/secrets.json
mkdir -p .wrangler/production
if [[ ! -f $config ]]; then
    "$wrangler" d1 create boredom-scores --update-config=false
    "$wrangler" d1 list --json | node --input-type=module -e '
        import {readFileSync, writeFileSync} from "node:fs";
        const db = JSON.parse(readFileSync(0,"utf8")).find(d => d.name === "boredom-scores");
        if (!db?.uuid) throw Error("Missing boredom-scores D1 ID");
        const config = JSON.parse(readFileSync("wrangler.jsonc","utf8").replace(/^\s*\/\/.*$/gm,""));
        config.name = "boredom-scores";
        config.workers_dev = true;
        config.d1_databases = [{ binding:"DB", database_name:db.name, database_id:db.uuid }];
        writeFileSync(process.argv[1], JSON.stringify(config,null,2)+"\n",{flag:"wx"});
    ' "$config"
    printf '{"API_SECRET":"%s"}\n' "$(openssl rand -hex 32)" > "$secrets"
fi
[[ -s $secrets ]] || { echo "Restore $secrets before redeploying." >&2; exit 1; }
"$wrangler" d1 migrations apply boredom-scores --config "$config" --remote --force
"$wrangler" deploy --config "$config" --secrets-file "$secrets"
