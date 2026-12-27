# Local arcade benchmarks

Use a Linux checkout with Python 3.11+, Go 1.26+, Node 24, npm and curl.
Prepare the word lists and local Worker dependencies first.

```sh
python3 fetch_words.py
npm ci --prefix worker
```

## Puzzle generation

Run from the repository root. Use a fixed revision as the baseline so the
comparison still works after the default branch advances.

```sh
python3 bench/puzzle_compare.py 378f2b4 HEAD --count 120 --runs 3 --json times.json
```

This checks initial game state before reporting timings. It warms each mode,
rotates through sizes and difficulties and alternates revision order. Each
sample measures a single game constructor, excluding imports, drawing and
input. For an overall speed ratio divide the sum of the baseline times by
the sum of the candidate times. Counting an equal number of boards per game
does not imply that players choose those games equally often.

See [puzzle verification](PUZZLE_VERIFICATION.md) for the separate tests of
solvability, uniqueness, difficulty and daily compatibility.

## SSH

```sh
bench/run_loadtest.sh --ref 378f2b4 --ref HEAD --levels "1 12" \
    --sessions 24 --source-ips 4 --unit-limits --out ssh.json
```

The harness starts disposable loopback servers and a local Wrangler Worker
with synthetic players. Both revisions use the current checkout's Worker
and migrations. The revision selects the Go server and Python game. Use
`--unit-limits` on a systemd user session to apply the service's memory
and task limits. Omit it where user scopes are unavailable.

A client opens a PTY, waits for the dashboard, opens Five, then exits.
Dashboard latency starts at the shell request and game latency starts at the
keypress. Check accepted, refused, full and error counts separately. Only
accepted sessions contribute to the latency percentiles. Check that
`game_modes` shows ranked play before comparing score service costs.

The harness uses `-debuggable` on builds supporting that option to sample
process memory. Use only disposable credentials for these runs. The highest
PSS sample is taken at the board barrier and can miss startup allocations.
File descriptor checks exclude idle pooled API sockets.

## Worker and D1

```sh
node bench/worker-bench.mjs --scales 100,1000,3000 --out worker.json
npm test --prefix worker
```

Miniflare runs the bundled Worker on disposable databases. The report includes
request time, throughput, SQL query plans and rows read. Compare the same
dataset sizes and record the migration set. The Worker tests also check ranks,
streaks, comparisons, recaps and HTML without the optional query indexes.

All of these are local tests. They exclude internet latency and Discord startup.
