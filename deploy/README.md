# Running the SSH arcade

For a quick friends test, run [Local](#local) and [Discord](#discord) on
your laptop. Discord connects outbound, so friends can play there even if
they cannot SSH into your machine. For public SSH and an always-on bot, use
[a VM](#public-test) with the [Worker](#worker-and-d1).

## Local

Use Linux, Python 3.11+, Go 1.26+, Node 24 LTS, npm, curl and OpenSSH.
The first build downloads the pinned dictionaries and Go modules.

For unranked play, run this from the repository root.

```sh
./install.sh --build
(cd server && go run .)
```

For the complete daily service, stop the unranked server first.

```sh
npm ci --prefix worker
./deploy/local.sh
```

Open [the leaderboard](http://127.0.0.1:8787/) and run
`ssh -p 2222 localhost` in another terminal. Use `l` for rankings and
`p` for stats on the dashboard. Ctrl-C in the server terminal stops both
services. Local D1 data and development secrets live under
`worker/.wrangler/`. Both modes share the SSH host key in `server/`.

Any authenticated public key can play. Pick a particular identity with
`ssh -o IdentitiesOnly=yes -i ~/.ssh/id_ed25519 -p 2222 localhost`.
The same key keeps the same alias and history. Each game has one ranked
attempt per UTC day. Leaving the board keeps its clock running, and
disconnecting forfeits open attempts. Reconnect after midnight for the new set.

## Puzzle archive

Run `./deploy/archive-local.sh` once from this checkout on a Linux desktop
with systemd, curl, Python 3.11+ and time zone data. It starts a background
import and enables a user timer. The first pass takes about 20 minutes.
Watch it with `journalctl --user -u boredom-archive.service -f`. To stop
collection, run `systemctl --user disable --now boredom-archive.timer`
and `systemctl --user stop boredom-archive.service`. For a single update
without a timer, run `python3 -m boredom.collect`.

In Discord choose a game, then **Archive**, then a date. In chat,
`/arcade archive` opens a game picker. Wordle uses the [Wordle answer history](https://github.com/eithan/wordlelist)
from June 2021 onward. Each date plays its recorded answer. On days when
the word changed, Wordle uses the revised answer. Wordle is archive-only in Discord.
In the Activity, open `/wordle` and choose **Archive** to pick a date.
**Invite friends** opens Discord's invite dialog. Players joining that Activity
within 30 minutes start on the selected date. The calendar also lets you pick
the same date independently. The bar chart compares first attempts in that
channel. Retries leave the first score intact.
Run the archive collector before starting the bot. In SSH, press **a**, pick
a date, then a game. Use arrow keys to
move, brackets to change months, braces to jump a year and Enter to
select. Esc goes back. SSH and chat replays are unranked and restart when reopened.

The collector reads dated starting positions and answers from AWA Games.
Crossclimb also uses Solve.wiki for the starting order and Answers.Today
for the complete puzzles on July 20 and October 19, 2025. Puzzle #13 has
no verified entry. These are third-party transcripts. Run the collector
once to backfill an older answer-only database. A puzzle appears only
when its recorded board matches its stored answer, or when a supplied
board exists. Supplied boards take priority on their Pacific date.

Discord ranks supplied or independently confirmed puzzles. Missing games
stay pending. At midnight Pacific, the same puzzle becomes an unranked
replay. SSH generates its own daily puzzles using UTC seeds and offers
past puzzles separately.

The timer checks hourly, including after missed runs. It fetches only
missing entries. A source outage or format change can leave gaps. Check
the journal for dates and game names. Both clients read the same SQLite
file, `.archive/answers.db` locally or `/var/lib/boredom-archive/answers.db`
on the VM. Back up this file with SQLite's backup command. Keep it private
as it includes today's answers. The offline game does not need the archive.

## Discord

1. Make a **dedicated** application at the [Discord Developer Portal](https://discord.com/developers/applications).
   The bot syncs this application's server commands at startup. Leave
   **Interactions Endpoint URL** blank. It uses Discord's Gateway.
2. In **Installation**, select **Guild Install** and include `bot` and
   `applications.commands` with View Channels, Send Messages and Attach Files. Use
   the install link to add the bot to your test server. No admin permission,
   message content access or privileged intents are needed.
3. Enable Developer Mode under Discord's Advanced settings. Right-click
   your server and copy its **Server ID**. Get the **bot token** from the
   app's Bot page. Keep it out of chat, source control and shell history.
4. For the laptop test, start `./deploy/local.sh` first. In another
   terminal at the repository root run the following. The launcher prompts
   for the server ID and hidden token. Stop it with Ctrl-C.

```sh
uv venv discord_bot/.venv
uv pip install --python discord_bot/.venv/bin/python -r discord_bot/requirements.txt
./deploy/discord-local.sh
```

Use the **same Python minor release** as the SSH game. If you change it,
recreate the venv with `uv venv --python /usr/bin/python3 discord_bot/.venv`.
The local service uses development secrets and local D1. Public deployment
starts with fresh identities and scores unless you explicitly migrate both.

| Command | Result |
| --- | --- |
| `/boredom` | Open the menu. Tap a puzzle to start or resume it. |
| `/tango`, `/binairo`, `/binairoplus`, `/binairo-plus`, `/binary` | Tango |
| `/queens`, `/crowns` | Queens |
| `/zip`, `/circuit` | Zip |
| `/patches`, `/patchwork` | Patches |
| `/sudoku`, `/minisudoku`, `/mini-sudoku` | Mini Sudoku |
| `/fusion`, `/sumbreak`, `/sum-break` | Sumbreak |
| `/wend`, `/crossclimb`, `/pinpoint` | Activity-only daily puzzles. |
| `/wordle` | Play Wordle immediately. Use Archive to change dates. Choose the boredom app if another app also offers `/wordle`. |
| `/arcade archive` | Pick a past date and play an unranked puzzle in chat. |
| `/arcade menu` | Open the private game picker in chat without launching the Activity. |
| `/arcade play` | Use the private chat controls even when Activities are enabled. |
| `/arcade ssh` | Show your Discord username and the SSH command when hosted. |
| `/arcade ranks` | Post today's top ten, optionally for a single game. |
| `/arcade compare friend:example` | Compare today's wins. Use Discord usernames from this server. Supply `player` to compare two friends. |
| `/arcade answers` | Privately show yesterday's solution after midnight Pacific. |

Discord reserves a [command with subcommands](https://docs.discord.com/developers/interactions/application-commands#subcommands-and-subcommand-groups).
The old utilities moved to `/arcade` so `/boredom` works by itself.

Discord rankings and comparisons are private to the configured server.
The bot uses verified Discord usernames, and the Worker stores them with
server-specific player IDs. Only SSH aliases appear on the public board.
Apply migrations through 0004 before deploying the new Worker and bot together.
Older records have no server ID and stay off Discord leaderboards.

Discord attempts reset at midnight Pacific. The clock starts on the first move.
Leaving the board, switching away, and opening settings or help pause it.
It also pauses after 60 seconds of inactivity. Wordle counts guesses only.
The bot saves Wordle Activity guesses in its private SQLite database so players
can resume. Others in the channel see usernames, colour grids and guess counts.
Archive streaks count consecutive wins in completion order, regardless of date.
Reopen a game if its chat buttons expire after 15 minutes.
Restarting the bot loses other unfinished boards, but saved scores remain.
Run just one copy of the bot per application. Keep the seed secret, game
archive and generator stable across the answer window.

### Daily Discord results

Each completed ranked daily posts a result card in the channel where it
was finished. The message tags only the player who finished. Archive results
are never posted to chat automatically.

The first successful Boredom command each Pacific day posts yesterday’s
server recap in that channel. Days without wins are skipped. The bot
mentions each solver at most once, within Discord’s message limits.
The streak counts consecutive days with at least one server win.
The attachment lists up to ten players per game. Without Attach Files
the bot falls back to text. The Play now button opens today's menu.

The bot keeps Discord IDs and small avatar thumbnails for recent players
in its own local SQLite cache. Keep the directory private and persistent
across restarts to retain the daily send record. Locally this lives under
`~/.local/state/boredom/discord/` by default. The system service uses
`/var/lib/boredom-discord/`. Only the configured guild receives results.

### Embedded Activity

For a local practice preview without a Discord login, run the following
from the repository root. Visit http://127.0.0.1:8878/ on the same machine.
This separate demo uses throwaway puzzles and never writes ranked scores.

```sh
npm ci --prefix activity
npm run build --prefix activity
discord_bot/.venv/bin/python -m discord_bot.preview
```

The default launcher uses the chat picker. To enable the embedded board:

1. In the [Discord Developer Portal](https://discord.com/developers/applications),
   enable **Activities** for the same application, including the desired
   mobile and desktop platforms. Under **OAuth2**, add `https://127.0.0.1`
   as the [SDK redirect placeholder](https://docs.discord.com/developers/activities/building-an-activity).
   Keep the bot's Interactions Endpoint URL blank.
2. Start `./deploy/local.sh`. In another terminal run
   `./deploy/discord-local.sh --activity` **instead of** the chat-only launcher.
   Enter the OAuth2 client secret, server ID and bot token at the prompts.
   Both secrets stay on the host.
3. Give the Activity origin an HTTPS address. For a temporary test, run
   `cloudflared tunnel --url http://127.0.0.1:8877` with cloudflared installed.
   In Activities → URL Mappings, map prefix `/` to the generated
   `*.trycloudflare.com` hostname. Only expose **8877**. The practice
   preview, Wrangler and SSH are separate services. A new temporary tunnel
   URL requires a new mapping.
4. In Discord, try `/boredom`, then `/patchwork`. Authorize the `identify`
   scope. Check that testers can use Activities in that channel. The gear opens
   themes and per-game settings, including the square Terminal theme.
   Use **?** for controls. Chat and the Activity share one ranked attempt.

For a permanent install, build the Activity on your development machine.
Copy `activity/index.html` and the contents of `activity/dist/`
into the matching paths under `/opt/boredom/activity/`
on the VM. Preserve the `dist/` subdirectory. Set `DISCORD_CLIENT_SECRET`
alongside the bot token in the root-only Discord environment file. Restart
the bot, route a dedicated HTTPS hostname to `127.0.0.1:8877` via a reverse
proxy or named tunnel and update the Discord URL mapping. Serve all paths
from that origin, including `/api/`. Keep the Python archive and bot in sync.

## Public test

Create an Ubuntu 24.04 VM with a public IPv4 address, for example an
[Oracle Always Free](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm)
Ampere A1 with 1 OCPU and 6 GB. Check the free label and cost estimate.
Keep your admin SSH on 22. For the game, allow inbound TCP **2222** in the
subnet's VCN security list or NSG and in the VM firewall. Restrict it to
your friends' public IPs for a closed test. Anyone who can reach this port
and has a key can play. On Ubuntu, inspect `sudo iptables -L INPUT -n --line-numbers`
and add the allow rule before any final REJECT. Persist it across reboots.
Use the IP directly or a DNS-only A record. Leave the primary admin key private.

## Worker and D1

For ranked hosting, run these commands from the repository root.

```sh
npm ci --prefix worker
(cd worker && npx wrangler login)
./deploy/worker.sh
```

The first deployment creates a fresh `boredom-scores` D1 database and a
private API secret. Subsequent deployments reuse `worker/wrangler.production.json`
and `worker/.wrangler/production/secrets.json`. Back these up privately.
The script applies pending migrations and deploys the leaderboard and API.
Local scores and the Discord Activity stay separate.

When updating an existing D1 database (including the local Wrangler database
used by the Windows watcher, which copies `worker/src` and `wrangler.jsonc`
without running migrations automatically), apply pending migrations explicitly
from the `worker` directory with `npx wrangler d1 migrations apply boredom --local` (or `--remote` for a
deployed D1 instance). Migration `0005_query_indexes.sql` is additive and
creates covering indexes for daily rankings, recap streaks and comparisons. The Worker also supports databases with migrations 0001–0004 alone.

To play through the deployed API after building the arcade, run
`BOREDOM_API_URL=https://your-worker.workers.dev ./deploy/cloud-ssh.sh`
with the URL Wrangler printed. This starts SSH locally and keeps production
identity and seed keys in `worker/.wrangler/production/`. For a public VM,
use the same API secret there. Set SSH_HOST and SSH_PORT in the production
config to the VM’s DNS-only hostname and port and redeploy. The public
leaderboard hides localhost connection instructions.

## Linux VM

Build the archive and server from the same checkout. For Oracle Ampere use
`arm64` below, or `amd64` for an x86 VM. Use the same Python minor release
on every host serving a given daily set. Roll out generator or dictionary
changes at a UTC day boundary after draining existing sessions.

```sh
./install.sh --build
(cd server && CGO_ENABLED=0 GOOS=linux GOARCH=arm64 go build -o ../deploy/boredom-ssh .)
ssh ubuntu@YOUR_VM 'mkdir -p ~/arcade/discord_bot'
scp deploy/boredom-ssh boredom.pyz deploy/*.service deploy/*.timer ubuntu@YOUR_VM:arcade/
scp discord_bot/*.py discord_bot/requirements.txt ubuntu@YOUR_VM:arcade/discord_bot/
```

Log into the VM with your admin key, then run `cd ~/arcade`. On first install:

```sh
sudo useradd --system --user-group --home-dir /var/lib/boredom --shell /usr/sbin/nologin boredom
sudo install -d -m 0755 /opt/boredom
sudo install -m 0755 boredom-ssh /opt/boredom/
sudo install -m 0644 boredom.pyz /opt/boredom/
sudo install -m 0644 boredom.service boredom-archive.service boredom-archive.timer /etc/systemd/system/
sudo install -d -m 0700 /etc/boredom
```

Create a root-owned, mode 0600 file at `/etc/boredom/ssh.env` with
`sudo install -m 0600 /dev/null /etc/boredom/ssh.env` **only on first setup**.
Use `sudoedit /etc/boredom/ssh.env` to enter the following. For unranked
play use just the first line. Generate independent identity and seed keys
with `openssl rand -hex 32` twice.

```ini
BOREDOM_LISTEN=:2222
BOREDOM_API_URL=https://<worker-hostname>
BOREDOM_API_SECRET=<same value as API_SECRET>
BOREDOM_IDENTITY_SECRET=<stable identity key>
BOREDOM_SEED_SECRET=<stable puzzle key>
```

Back up these values and the generated host key in
`/var/lib/boredom/host_ed25519`. Changing the identity key disconnects
players from their saved stats. Keep development keys out of production.

```sh
sudo systemctl daemon-reload
sudo systemctl enable --now boredom.service boredom-archive.timer
sudo systemctl start --no-block boredom-archive.service
sudo journalctl -u boredom.service -n 30
sudo ssh-keygen -lf /var/lib/boredom/host_ed25519
```

Share the fingerprint and `ssh -p 2222 YOUR_VM`. Test from outside the VM,
complete a game and check the Worker URL. Its public page caches for up to
one minute. Keep the previous archive and binary for rollback.

Schedule restarts after ranked games finish. Active games live in memory.
A restart can leave an unfinished attempt spent for the day. Back up the
score and archive databases before switching versions and retain the previous
Worker source as well as the bot release for rollback. Verify saved scores
and streaks after switching. A page load alone cannot confirm score writes.

At startup `boredom-ssh` compiles `boredom.pyz` once into a sealed in-memory
file, so replacing `boredom.pyz` on disk does not affect running sessions and
requires draining/restarting `boredom.service` to take effect. By default the
listener caps connections at `-max-conns 64` and `-max-conns-per-ip 8` per IPv4
address or IPv6 `/64` (so nine concurrent clients behind a single NAT/router
reach the per-address cap before seeing the arcade-full message). If the SSH
port sits behind a TCP tunnel, NAT or proxy that hides client addresses, enforce
per-address limits at the proxy and pass `-max-conns-per-ip 0` to `boredom-ssh`.

### Always-on Discord bot

Stop the laptop bot first. From `~/arcade` on the VM, after enabling ranked
play, install the same bot files and dependencies:

```sh
sudo apt-get install python3-venv fonts-dejavu-core
sudo install -d -m 0755 /opt/boredom/discord_bot
sudo install -m 0644 discord_bot/*.py /opt/boredom/discord_bot/
sudo python3 -m venv /opt/boredom/venv
sudo /opt/boredom/venv/bin/python -m pip install -r discord_bot/requirements.txt
sudo install -m 0644 boredom-discord.service /etc/systemd/system/
sudo install -m 0600 /dev/null /etc/boredom/discord.env  # first setup only
sudoedit /etc/boredom/discord.env
```

Put `DISCORD_GUILD_ID=...` and `DISCORD_BOT_TOKEN=...` on separate lines.
Run `sudo systemctl daemon-reload` and `sudo systemctl enable --now boredom-discord.service`.
Check `sudo journalctl -u boredom-discord.service -n 30` and test
`/boredom` in Discord. The bot reads the same Worker settings and
imports the games from the deployed archive. Chat controls use outbound
connections only. See [Embedded Activity](#embedded-activity) for the web UI.

### Optional later switch to port 22

1. Keep an existing admin connection open. In the Oracle VCN security list
   or attached NSG, allow TCP 22222 only from your admin IP. Add the same
   rule to the VM firewall. On Ubuntu inspect `sudo iptables -L INPUT -n --line-numbers`
   and insert accepts before the image's final REJECT. Persist the rules.
2. Add 22222 as a second admin SSH port. Check `sudo sshd -t` and the actual
   listeners with `sudo ss -ltnp`, including `ssh.socket` on socket-activated
   images. **Verify a new admin login on 22222 before releasing port 22.**
3. Remove the admin listener on 22. Allow public TCP 22 in both the VCN and
   host firewall. Wish binds 22 directly with CAP_NET_BIND_SERVICE.
4. Set `BOREDOM_LISTEN=:22` in the VM environment and `SSH_PORT` to
   `"22"` in the Worker vars. Redeploy the Worker. Run
   `sudo systemctl restart boredom.service`. Check
   `sudo journalctl -u boredom.service -n 30`. Publish the host fingerprint
   from `sudo ssh-keygen -lf /var/lib/boredom/host_ed25519`.
5. Verify the public hostname from a different network, play one game,
   reconnect and check the leaderboard. Keep the previous archive and Go
   binary together for rollback. Restarting the service disconnects players.

The unit limits the service as a whole. Python children share the service
account and each gets a temporary configuration directory. There is no
per-player OS sandbox.
