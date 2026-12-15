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

## Discord

1. Make a **dedicated** application at the [Discord Developer Portal](https://discord.com/developers/applications).
   The bot syncs this application's server commands at startup. Leave
   **Interactions Endpoint URL** blank. It uses Discord's Gateway.
2. In **Installation**, select **Guild Install** and include `bot` and
   `applications.commands` with View Channels and Send Messages. Use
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
| `/boredom play` | Choose a game. Move or Guess opens a private form. Spaces separate moves. Circuit also has arrows. |
| `/boredom ssh` | Privately see your Discord alias and the SSH command when hosted. |
| `/boredom ranks` | Post today's top ten, optionally for a single game. |
| `/boredom compare friend:amber-7f32` | Post your wins and your friend's side by side. Supply `player` to compare any two aliases, including SSH aliases. |
| `/boredom answers` | Privately show one solution for yesterday's puzzle after 01:00 UTC, when the last SSH session has expired. |

Discord IDs and SSH keys get separate pseudonymous profiles on the same
leaderboard. Only successful Five attempts save the colour pattern, never
the guessed words. The comparison shows wins only. A Discord attempt lasts
one hour. Reopen the same game if its buttons expire after 15 minutes.
Restarting the bot loses unfinished boards, but saved scores remain.
Run just one copy of the bot per application. Keep the seed secret, game
archive and generator stable across the answer window.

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

Skip this section for unranked hosting. From `worker/`, run `npm ci`,
`npx wrangler login`, then `npx wrangler d1 create boredom`. Set the
returned database ID on the existing `DB` binding in `wrangler.jsonc`.
Set `vars` to e.g. `{"SSH_HOST":"203.0.113.42","SSH_PORT":"2222"}`
with your real VM address. Generate an API secret with `openssl rand -hex 32`
and keep a copy for the VM.
Use a DNS-only hostname for SSH. The Worker can use its own workers.dev URL.

```sh
npx wrangler d1 migrations apply boredom --remote
npx wrangler deploy
npx wrangler secret put API_SECRET
```

Keep the same random API secret for the Go server. The Worker serves
the public leaderboard at `/`. The four private POST routes require the
bearer secret. Check that an unauthenticated POST to `/v1/session` fails.

## Linux VM

Build the archive and server from the same checkout. For Oracle Ampere use
`arm64` below, or `amd64` for an x86 VM. Use the same Python minor release
on every host serving a given daily set. Roll out generator or dictionary
changes at a UTC day boundary after draining existing sessions.

```sh
./install.sh --build
(cd server && CGO_ENABLED=0 GOOS=linux GOARCH=arm64 go build -o ../deploy/boredom-ssh .)
ssh ubuntu@YOUR_VM 'mkdir -p ~/arcade/discord_bot'
scp deploy/boredom-ssh boredom.pyz deploy/*.service ubuntu@YOUR_VM:arcade/
scp discord_bot/*.py discord_bot/requirements.txt ubuntu@YOUR_VM:arcade/discord_bot/
```

Log into the VM with your admin key, then run `cd ~/arcade`. On first install:

```sh
sudo useradd --system --user-group --home-dir /var/lib/boredom --shell /usr/sbin/nologin boredom
sudo install -d -m 0755 /opt/boredom
sudo install -m 0755 boredom-ssh /opt/boredom/
sudo install -m 0644 boredom.pyz /opt/boredom/
sudo install -m 0644 boredom.service /etc/systemd/system/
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
sudo systemctl enable --now boredom.service
sudo journalctl -u boredom.service -n 30
sudo ssh-keygen -lf /var/lib/boredom/host_ed25519
```

Share the fingerprint and `ssh -p 2222 YOUR_VM`. Test from outside the VM,
complete a game and check the Worker URL. Its public page caches for up to
one minute. Keep the previous archive and binary for rollback.

### Always-on Discord bot

Stop the laptop bot first. From `~/arcade` on the VM, after enabling ranked
play, install the same bot files and dependencies:

```sh
sudo apt-get install python3-venv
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
`/boredom play` in Discord. The bot reads the same Worker settings and
imports the games from the deployed archive. It needs no inbound port.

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
