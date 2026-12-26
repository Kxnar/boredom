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
import py_compile, sys, tempfile, zipfile
from pathlib import Path

with tempfile.TemporaryDirectory() as td, open(sys.argv[1], "wb") as stream:
    td = Path(td)
    stream.write(b"#!/usr/bin/env python3\n")
    with zipfile.ZipFile(stream, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("__main__.py", "from boredom.__main__ import main\nmain()\n")
        for p in sorted(Path("boredom").glob("*.py")):
            z.write(p)
            cfile = td / (p.stem + ".pyc")
            py_compile.compile(
                str(p),
                cfile=str(cfile),
                dfile=str(p),
                doraise=True,
                invalidation_mode=py_compile.PycInvalidationMode.UNCHECKED_HASH,
            )
            z.write(cfile, str(p.with_suffix(".pyc")))
        for p in sorted(Path("boredom").glob("data/*.txt")):
            z.write(p)
PY
chmod 755 "$temp"
mv -f "$temp" "$target"
echo "Built $target"
