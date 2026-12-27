#!/usr/bin/env bash
# Load-test the SSH arcade against a throwaway local Worker and D1 database.
# Nothing here contacts a deployed service: every listener is on 127.0.0.1,
# secrets are generated per run, and all state is deleted on exit.
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd)

usage() {
    cat <<'USAGE'
Usage: bench/run_loadtest.sh [options]
  --levels "1 4 8 12 16"  simultaneous players to test
  --sessions N            minimum sessions per level (default 48, at least 3 rounds)
  --open-game KEY         game to open from the home screen (default 7, Five; "" for none)
  --max-sessions N        pass -max-sessions to the server
  --max-conns N           pass -max-conns to the server
  --max-conns-per-ip N    pass -max-conns-per-ip to the server
  --source-ips N          spread clients over N loopback addresses (default 1)
  --flood N               first hold N unauthenticated connections open
  --ref REV               build the SSH server and game from another commit.
                          Repeat to compare several builds, alternating between
                          them at every level.
  --abrupt                drop TCP after the board renders
  --read-delay DURATION   wait before consuming each output chunk (e.g. 100ms)
  --hold DURATION         hold all sessions before closing them (default 300ms)
  --unit-limits           run the server under deploy/boredom.service's MemoryMax
                          and TasksMax, in a transient user scope, and report
                          what the kernel charged to it
  --unranked              skip the Worker and run without rankings
  --out FILE              write a JSON report
USAGE
}

levels="1 4 8 12 16" sessions=48 game=7 sources=1 flood=0 ranked=1 unit=0 out=
refs=() limits=() clients=()
while (($#)); do
    case $1 in
        --levels) levels=$2; shift 2 ;;
        --sessions) sessions=$2; shift 2 ;;
        --open-game) game=$2; shift 2 ;;
        --max-sessions | --max-conns | --max-conns-per-ip) limits+=("-${1#--}" "$2"); shift 2 ;;
        --source-ips) sources=$2; shift 2 ;;
        --flood) flood=$2; shift 2 ;;
        --ref) refs+=("$2"); shift 2 ;;
        --abrupt) clients+=(-abrupt); shift ;;
        --read-delay | --hold) clients+=("-${1#--}" "$2"); shift 2 ;;
        --unit-limits) unit=1; shift ;;
        --unranked) ranked=0; shift ;;
        --out) out=$(realpath -m "$2"); shift 2 ;;
        -h | --help) usage; exit ;;
        *) usage >&2; exit 2 ;;
    esac
done
((${#refs[@]})) || refs=(worktree)

base=${BOREDOM_BENCH_TMP:-${XDG_CACHE_HOME:-$HOME/.cache}/boredom}
mkdir -p "$base"
tmp=$(mktemp -d "$base/tmp-loadtest-XXXXXX")
pids=()
cleanup() {
    local status=$? pid
    trap - EXIT INT TERM
    # Each service leads its own process group, so children go with it.
    for pid in "${pids[@]}"; do kill -TERM -- "-$pid" 2>/dev/null || :; done
    for _ in {1..50}; do
        local alive=0
        for pid in "${pids[@]}"; do if kill -0 -- "-$pid" 2>/dev/null; then alive=1; fi; done
        ((alive)) || break
        sleep 0.1
    done
    for pid in "${pids[@]}"; do kill -KILL -- "-$pid" 2>/dev/null || :; done
    wait 2>/dev/null || :
    if ((status)); then
        for log in "$tmp"/*.log; do
            if [[ -s $log ]]; then echo "--- ${log##*/}" >&2; tail -n 20 "$log" >&2; fi
        done
    fi
    rm -rf -- "$tmp"
    exit "$status"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

umask 077
# Keep deployment credentials and personal settings away from everything below.
unset "${!BOREDOM_@}" "${!CLOUDFLARE_@}" "${!CF_@}" "${!DISCORD_@}" "${!WRANGLER_@}"
mkdir -p "$tmp"/{home,config,results}
export TMPDIR="$tmp" NO_PROXY=127.0.0.1,localhost no_proxy=127.0.0.1,localhost
# install.sh can fetch missing build inputs. Require a prepared offline tree.
for name in answers extra_answers wordle-{4,5,6}-{guess,mystery}; do
    [[ -s $root/boredom/data/$name.txt ]] || { echo "Prepare the word lists before benchmarking." >&2; exit 1; }
done

echo "Building in $tmp" >&2
(cd "$root/server" && go build -o "$tmp/sshload" ./cmd/sshload)
builds=()
for i in "${!refs[@]}"; do
    ref=${refs[i]} build="$tmp/build-$i"
    mkdir -p "$build"
    if [[ $ref == worktree ]]; then
        source=$root
    else
        source="$build/src"
        mkdir -p "$source"
        git -C "$root" archive "$ref" server boredom install.sh fetch_words.py | tar -x -C "$source"
        # Word lists are downloaded build inputs, pinned by digest.
        cp -n "$root"/boredom/data/{answers,extra_answers,wordle-*}.txt "$source/boredom/data/"
    fi
    (cd "$source/server" && go build -o "$build/boredom-ssh" .)
    mkdir "$build/pack"
    cp -r "$source/boredom" "$source/install.sh" "$source/fetch_words.py" "$build/pack/"
    (cd "$build/pack" && ./install.sh --build >/dev/null)
    mv "$build/pack/boredom.pyz" "$build/"
    builds+=("$build")
done

secret() { python3 -c 'import secrets; print(secrets.token_hex(32))'; }
if ((ranked)); then
    if [[ ! -x $root/worker/node_modules/.bin/wrangler ]]; then
        echo "Run npm ci --prefix worker first." >&2
        exit 1
    fi
    # Wrangler writes build output beside its config, so give it a copy.
    mkdir "$tmp/worker"
    cp -r "$root"/worker/{src,migrations,wrangler.jsonc,package.json,tsconfig.json} "$tmp/worker/"
    ln -s "$root/worker/node_modules" "$tmp/worker/node_modules"
    export WRANGLER_SEND_METRICS=false WRANGLER_HIDE_BANNER=true CLOUDFLARE_CF_FETCH_ENABLED=false
    export WRANGLER_LOG_PATH="$tmp/wrangler-logs" WRANGLER_REGISTRY_PATH="$tmp/registry"
    api_secret=$(secret)
    printf 'API_SECRET=%s\n' "$api_secret" >"$tmp/worker.env"
    wrangler="$root/worker/node_modules/.bin/wrangler"
    (cd "$tmp/worker" && XDG_CONFIG_HOME="$tmp/config" CI=1 "$wrangler" d1 migrations apply boredom \
        --local --persist-to "$tmp/d1" --force >"$tmp/migrate.log" 2>&1)
    read -r port inspector < <(python3 -c '
import socket
s = [socket.create_server(("127.0.0.1", 0)) for _ in range(2)]
print(*(x.getsockname()[1] for x in s))')
    (cd "$tmp/worker" && XDG_CONFIG_HOME="$tmp/config" exec setsid "$wrangler" dev --local \
        --ip 127.0.0.1 --port "$port" --inspector-ip 127.0.0.1 --inspector-port "$inspector" \
        --persist-to "$tmp/d1" --env-file "$tmp/worker.env" --var SSH_HOST:localhost \
        --log-level warn --show-interactive-dev-session=false) >"$tmp/worker.log" 2>&1 </dev/null &
    worker_pid=$!
    pids+=("$worker_pid")
    code=
    for _ in {1..200}; do
        kill -0 "$worker_pid"
        code=$(curl -q -s --max-time 1 -o /dev/null -w '%{http_code}' "http://127.0.0.1:$port/v1/session" || :)
        [[ $code == 401 ]] && break
        sleep 0.1
    done
    if [[ $code != 401 ]]; then
        echo "The local Worker did not start with a protected API." >&2
        exit 1
    fi
    export BOREDOM_API_URL="http://127.0.0.1:$port" BOREDOM_API_SECRET=$api_secret
    BOREDOM_IDENTITY_SECRET=$(secret) BOREDOM_SEED_SECRET=$(secret)
    export BOREDOM_IDENTITY_SECRET BOREDOM_SEED_SECRET
fi

# Port 0 lets the kernel choose a free port, which the server then logs.
servers=() addrs=()
for i in "${!builds[@]}"; do
    build=${builds[i]}
    mkdir "$build/homes"
    flags=()
    # Commits before the limit flags take none of these. Later ones hide their
    # memory and descriptors from other processes unless asked not to.
    help=$("$build/boredom-ssh" -h 2>&1 || :)
    if [[ $help == *-max-sessions* ]]; then flags=(-debuggable "${limits[@]}"); fi
    # With --scope, systemd-run sets up the cgroup and then becomes the server.
    scope=()
    if ((unit)); then
        scope=(systemd-run --user --scope --quiet --collect)
        while IFS= read -r setting; do scope+=(-p "$setting"); done \
            < <(grep -E '^(MemoryMax|TasksMax)=' "$root/deploy/boredom.service")
    fi
    # The parent may reach the readiness loop before the child redirects.
    : >"$tmp/ssh-$i.log"
    TMPDIR="$build/homes" setsid "${scope[@]}" "$build/boredom-ssh" -listen 127.0.0.1:0 -archive "$build/boredom.pyz" \
        -host-key "$build/host_ed25519" -python "$(command -v python3)" "${flags[@]}" \
        >"$tmp/ssh-$i.log" 2>&1 </dev/null &
    servers+=($!)
    pids+=($!)
    addr=
    for _ in {1..100}; do
        kill -0 "${servers[i]}"
        addr=$(sed -n 's/.*listening on \(127\.0\.0\.1:[0-9]*\),.*/\1/p' "$tmp/ssh-$i.log")
        [[ -n $addr ]] && break
        sleep 0.05
    done
    [[ -n $addr ]] || { echo "The SSH server did not start." >&2; exit 1; }
    addrs+=("$addr")
done

status=0 n=0
for level in $levels; do
    rounds=$(((sessions + level - 1) / level))
    if ((rounds < 3)); then rounds=3; fi
    for i in "${!builds[@]}"; do
        file=$(printf '%s/results/%03d.json' "$tmp" "$n")
        n=$((n + 1))
        "$tmp/sshload" -addr "${addrs[i]}" -server-pid "${servers[i]}" -concurrency "$level" \
            -rounds "$rounds" -open-game "$game" -source-ips "$sources" -flood "$flood" "${clients[@]}" -json >"$file" || status=1
        left=$(find "${builds[i]}/homes" -mindepth 1 | wc -l)
        if ((left)); then status=1; fi
        group=
        if ((unit)); then group=/sys/fs/cgroup$(sed -n 's/^0:://p' "/proc/${servers[i]}/cgroup"); fi
        python3 - "$file" "${refs[i]}" "$left" "$group" "$ranked" "$game" <<'PY'
import json, sys
path, ref, left, group, ranked, game = sys.argv[1:]
r = json.load(open(path))
r = {"build": ref, "leftover_home_entries": int(left), **r}
if group:
    read = lambda name: open(f"{group}/{name}").read().strip()
    # Peaks cover every level so far, so run levels in increasing order.
    r["cgroup"] = {
        "memory_peak_mib": int(read("memory.peak")) / 2**20, "memory_after_mib": int(read("memory.current")) / 2**20,
        "memory_max_mib": int(read("memory.max")) / 2**20,
        "tasks_peak": int(read("pids.peak")), "tasks_max": int(read("pids.max")),
        "oom_kills": int(dict(l.split() for l in read("memory.events").splitlines())["oom_kill"]),
    }
json.dump(r, open(path, "w"))
lat, o = r["latency_ms"], r["outcomes"]
cell = lambda k: f'{lat[k]["p50"]:7.0f}/{lat[k]["p95"]:<6.0f}' if k in lat else "      -       "
peak, after = r["peak"], r["after_drain"]
print(f'{ref[:12]:12} C={r["options"]["concurrency"]:<3}'
      f' ok {o.get("accepted", 0):<3} full {o.get("rejected", 0):<3} refused {o.get("refused", 0):<3} err {o.get("errored", 0):<2}'
      f' | p50/p95 ms: handshake {cell("handshake")} dashboard {cell("dashboard")} game {cell("open_game")}'
      f' | peak RSS {peak["total"]["rss_mib"]:6.1f} PSS {peak["total"]["pss_mib"]:6.1f} MiB,'
      f' {peak["server_fds"]["total"]} FDs, {peak["tasks"]} tasks'
      f' | leaked {r["leaked_fds"]} FDs, {r["leaked_processes"]} processes, {left} home files')
if c := r.get("cgroup"):
    print(f'  cgroup: memory peak {c["memory_peak_mib"]:.1f} of {c["memory_max_mib"]:.0f} MiB,'
          f' tasks peak {c["tasks_peak"]} of {c["tasks_max"]}, {c["oom_kills"]} OOM kills')
if f := r.get("flood"):
    print(f'  flood: {f["opened"]} opened, {f["held_without_authenticating"]} held;'
          f' player during: {f["player_during_flood"]}, after: {f["player_after_flood"]}')
if ranked == "1" and game and o.get("accepted", 0) != r.get("game_modes", {}).get("ranked", 0):
    sys.exit("Expected ranked sessions, check the local score service.")
for e in r.get("errors") or []:
    print("  " + e)
PY
    done
done

if [[ -n $out ]]; then
    mkdir -p "$(dirname "$out")"
    commit=$(git -C "$root" rev-parse --short HEAD)
    [[ -z $(git -C "$root" status --porcelain -- server boredom worker) ]] || commit+=-dirty
    python3 - "$out" "$commit" "${limits[*]}" "$tmp"/results/*.json <<'PY'
import datetime, json, os, platform, subprocess, sys
out, commit, limits, *files = sys.argv[1:]
cpu = next(l.split(":", 1)[1].strip() for l in open("/proc/cpuinfo") if l.startswith("model name"))
mem = int(open("/proc/meminfo").readline().split()[1]) // 1024
run = lambda *a: subprocess.run(a, capture_output=True, text=True).stdout.strip()
report = {
    "commit": commit, "finished": datetime.datetime.now(datetime.UTC).isoformat(timespec="seconds"),
    "server_limits": limits or "defaults",
    "machine": {"cpu": cpu, "threads": os.cpu_count(), "memory_mib": mem, "kernel": platform.release(),
                "python": platform.python_version(), "go": run("go", "version"), "node": run("node", "--version"),
                "load_average_at_end": os.getloadavg()},
    "results": [json.load(open(f)) for f in files],
}
json.dump(report, open(out, "w"), indent=2)
PY
    echo "Wrote $out" >&2
fi
exit "$status"
