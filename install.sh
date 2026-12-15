#!/bin/sh
set -eu
cd "$(dirname "$0")"
case "$#:${1-}" in
    0:) target="$HOME/.local/bin/boredom" ;;
    1:--build) target="$PWD/boredom.pyz" ;;
    *) echo "Usage: $0 [--build]" >&2; exit 2 ;;
esac
python3 fetch_words.py
dest=$(dirname "$target")
mkdir -p "$dest"
temp=$(mktemp "$dest/.boredom.XXXXXX")
trap 'rm -f "$temp"' EXIT
python3 - "$temp" <<'PY'
import sys, zipfile
from pathlib import Path
with open(sys.argv[1],"wb") as stream:
    stream.write(b"#!/usr/bin/env python3\n")
    with zipfile.ZipFile(stream,"w",zipfile.ZIP_DEFLATED) as z:
        z.writestr("__main__.py","from boredom.__main__ import main\nmain()\n")
        for pattern in ("*.py","data/*.txt"):
            for p in sorted(Path("boredom").glob(pattern)):
                z.write(p)
PY
chmod 755 "$temp"
mv -f "$temp" "$target"
echo "Built $target"
