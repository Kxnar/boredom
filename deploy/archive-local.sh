#!/usr/bin/env bash
# Keep collecting when neither game client is running.
set -euo pipefail
cd "$(dirname "$0")/.."
units="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
mkdir -p "$units"
cat > "$units/boredom-archive.service" <<UNIT
[Unit]
Description=Update boredom solution archive

[Service]
Type=oneshot
WorkingDirectory=$PWD
UMask=0077
ExecStart=/usr/bin/python3 -B -m boredom.collect
TimeoutStartSec=2h
UNIT
install -m 0644 deploy/boredom-archive.timer "$units/"
systemctl --user daemon-reload
systemctl --user enable --now boredom-archive.timer
systemctl --user start --no-block boredom-archive.service
