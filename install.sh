#!/bin/sh
set -eu
cd "$(dirname "$0")"
python3 fetch_words.py
dest="${HOME}/.local/bin"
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
mv -f "$temp" "$dest/boredom"
echo "Installed $dest/boredom"
