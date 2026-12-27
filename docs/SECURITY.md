# Security review

The review covers the public SSH listener, the game process and its control
socket, the scores Worker and D1, and the Discord Activity HTTP origin.
The archive collector, Discord slash commands and hosting accounts are outside this review. [Benchmarks](BENCHMARKS.md) use synthetic
players and disposable local databases.

## SSH

Any public key can play. A key identifies a ranked player across connections.
It does not establish who owns the account. Treat terminal input, window
dimensions, SSH requests and connection timing as untrusted.

The listener limits connections before authentication. Game capacity is
separate. The SSH server accepts a PTY and shell, validates window sizes,
coalesces resizes and rejects environment changes, execution requests,
subsystems and forwarding. Channel counts are bounded and the request loop
drains on teardown. Only keystrokes extend game idle time.

| Option | Default | Counts or controls |
| --- | ---: | --- |
| `-max-sessions` | 12 | Simultaneous games |
| `-max-conns` | 64 | TCP connections including handshakes |
| `-max-conns-per-ip` | 8 | Connections per IPv4 address or IPv6 /64 |
| `-idle-timeout` | 15m | Input idle time and SSH inactivity |
| `-max-timeout` | 1h | Connection lifetime |

The listener also limits reconnects with eight seconds of burst credit.
It refills at 16 connections per second across the server and four per source.
A zero connection limit disables the matching rate check. These controls
bound admission. They cannot guarantee availability during sustained overload.

A TCP proxy or NAT that hides client addresses makes everyone share one
allowance. Size the per-address limit for the expected group.
Enforce client limits at the proxy before disabling the per-address check with
`-max-conns-per-ip 0`. Keep the host key private, back it up and publish its
fingerprint separately. The server disables core dumps and same-user process
inspection by default. Reserve `-debuggable` for local profiling with synthetic
credentials.

## Game and scoring

At startup the server compiles the trusted zipapp with its configured Python
and seals the result in memory. Restart it after replacing the archive. Each
game starts under isolated Python with a temporary home, a fixed terminal
environment and no inherited ambient capabilities. Linux Landlock ABI 3 or
later restricts file access to runtime files, the game, read-only history and
the session directory. ABI 4 adds TCP restrictions and ABI 6 separates signal
and abstract Unix socket domains. Check the service log after the first game on older systems.
If Landlock is unavailable the server warns and runs with the other controls.
An error installing supported rules fails that session.

Before loading game code, the child caps its address space at 256 MiB, CPU
time at 300 seconds and open descriptors at 128, and disables core dumps.
Stricter inherited limits still apply. Idle time does not consume CPU time.

The service account remains shared. These restrictions do not provide a
separate OS identity, a virtual machine or independent resource accounting.
Keep game code and the interpreter under administrator control. Use a dedicated
service account and the unit limits in the [deployment guide](../deploy/README.md).

In ranked play the game exchanges JSON lines with Go on a private socket
at fd 3. Go limits each line to 256 KiB, checks game and event names, reserves
each attempt, and owns the clock. It consumes the matching live attempt before
saving. Retries reuse the original result and ID. Once a game exits,
the server may return its slot while the final score request completes. It
keeps that key reserved and limits pending cleanup to the game capacity. The game receives a daily seed
and public scores. Identity keys, API credentials and seed keys stay server-side.
Scores still rely on honest game code. Neither a public key nor result validation
proves that a person solved the puzzle unaided.

## Worker and D1

Remote API requests require HTTPS. The SSH client rejects redirects and bounds
response sizes and wait times. The Worker compares fixed-size credential
digests, accepts JSON objects up to 16 KiB and validates identifiers, dates,
scope, version and result fields. SSH dates follow UTC, with the previous day
accepted during the first hour. Discord uses the Pacific competition day.

Queries bind values and filter by scope. Database uniqueness and conditional
updates protect concurrent starts and retries. Private replies are marked
no-store. The public page shows SSH aliases, escapes displayed values and
uses a short cache lifetime with canonical day and category keys. Responses
disable content sniffing. Keep API credentials independent of identity and
seed keys. Rotate credentials if a trusted service is compromised.

By default the Worker accepts the existing shared `API_SECRET` for both
services. To separate them, set a distinct `DISCORD_API_SECRET` on the Worker
and use that value for the bot's `BOREDOM_API_SECRET`. Keep the original
credential on SSH. With both configured, the Worker checks the service scope
on every private route. This requires coordinated configuration. The Worker
does not rate-limit failed credentials across isolates. Use edge controls
where available.

## Discord Activity

Keep the HTTP origin on loopback behind the Activity proxy. A Discord identity
must match a bot launch receipt or a verified participant in the configured
server. Game actions require a confirmed ticket. Rooms come from verified
launch data. Board responses omit answers, seeds and internal identifiers.
The origin checks JSON input and bounds sessions, pending launches, invites and
cached session snapshots to 1,000 entries each, clearing expired records first.
Unconfirmed logins never evict confirmed players when the session table is full.
Sign-ins share a burst allowance of 30, replenished at two per second. New
logins wait for membership confirmation before starting background score work.

The origin sends a no-referrer policy, disables content sniffing and publishes
a report-only content security policy (`Content-Security-Policy-Report-Only`)
restricting scripts and styles to local assets and portraits to `self` or
`data:` URLs. Discord must be able to frame the page. Check the practice
preview and verify launches inside Discord on both desktop and mobile before
enabling enforcement.

## Verification

Run the offline suites from the repository root after installing dependencies
and building the Activity assets. Use a Python environment with the bot
dependencies for the last command.

```sh
(cd server && go vet ./... && go test -race ./...)
npm test --prefix worker
python3 -m unittest discover -s . -p 'test_*.py'
python -m unittest discord_bot.check
```
