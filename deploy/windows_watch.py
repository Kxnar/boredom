"""Local Boredom release builder for the Windows logon supervisor."""
import gzip
import io
import json
import logging
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
import zipfile

ROOT = Path(r"D:\Projects\boredom")
BASE = Path(os.environ["LOCALAPPDATA"]) / "Boredom"
STATE = BASE / "deploy.json.gz"
PY = BASE / "ssd/venv/Scripts/python.exe"
GIT = r"C:\Program Files\Git\cmd\git.exe"
SOURCES = ("activity", "boredom", "discord_bot", "worker/src")
FLAGS = subprocess.CREATE_NO_WINDOW


def run(*args, cwd=ROOT, env=None):
    proc = subprocess.run(args, cwd=cwd, capture_output=True, env=env,
                          timeout=120, creationflags=FLAGS)
    if proc.returncode:
        raise RuntimeError(f"{args[0]} failed: {proc.stderr.decode(errors='replace')[-1200:]}")
    return proc.stdout


def wanted(name):
    p = Path(name)
    if any(s.startswith(".") or s in {"node_modules", "dist", "__pycache__"}
           for s in p.parts) or ".test." in p.name:
        return False
    if p.parts[0] == "activity":
        return p.suffix in {".js", ".mjs", ".ts", ".css", ".html", ".svg"}
    if name.startswith("worker/src/"):
        return p.suffix in {".ts", ".js", ".json", ".html", ".css"}
    return p.parts[0] in {"boredom", "discord_bot"} and (
        p.suffix == ".py" or name.startswith("boredom/data/") and p.suffix == ".txt")


def trees():
    yield ROOT
    parent = Path.home() / ".t3/worktrees/boredom"
    for entry in (ROOT / ".git/worktrees").glob("*/gitdir"):
        path = Path(entry.read_text().strip()).parent
        if path.parent == parent and (path / ".git").is_file():
            yield path


def scan():
    result = {}
    for tree in trees():
        files = {}
        for folder in SOURCES:
            if not (tree / folder).is_dir():
                raise OSError(f"Incomplete checkout {tree}")
            for directory, dirs, names in os.walk(tree / folder, onerror=raise_error):
                dirs[:] = [d for d in dirs if not d.startswith(".") and
                           d not in {"node_modules", "dist", "__pycache__"}]
                for name in names:
                    path = Path(directory) / name
                    key = path.relative_to(tree).as_posix()
                    if wanted(key):
                        stat = path.stat()
                        files[key] = (stat.st_mtime_ns, stat.st_size)
        result[str(tree)] = files
    return result


def raise_error(exc):
    raise exc


def baseline(tree):
    data = run(GIT, "archive", "--format=zip", "HEAD", *SOURCES, cwd=tree)
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        return {key: archive.read(key).decode().replace("\r\n", "\n")
                for key in archive.namelist() if wanted(key)}


def merge(key, old, new, live):
    if live == old or live == new:
        return new
    if None not in (old, new, live):
        with tempfile.TemporaryDirectory(dir=BASE) as tmp:
            paths = [Path(tmp) / name for name in ("live", "old", "edit")]
            for path, content in zip(paths, (live, old, new)):
                path.write_bytes(content.encode())
            try:
                return run(GIT, "merge-file", "-p", *paths).decode()
            except RuntimeError:
                pass
    raise ValueError(f"Conflicting edits in {key}. Reconcile the worktrees.")


def candidate(snapshot, state):
    live = state.get("live", {}).copy()
    seen = {}
    for tree, files in snapshot.items():
        stamps = state.get("stamps", {}).get(tree, {})
        now = {key: state["seen"][tree][key] if stamps.get(key) == list(stamp)
               else (Path(tree) / key).read_text(encoding="utf8")
               for key, stamp in files.items()}
        seen[tree] = now
        if not state:
            if tree == str(ROOT):
                live = now.copy()
            continue
        old = state["seen"].get(tree)
        if old is None:
            old = baseline(tree)
        for key in old.keys() | now.keys():
            if now.get(key) == old.get(key):
                continue
            value = merge(key, old.get(key), now.get(key), live.get(key))
            if value is None:
                live.pop(key, None)
            else:
                live[key] = value
    return dict(live=live, seen=seen, stamps={
        tree: {k: list(v) for k, v in files.items()} for tree, files in snapshot.items()
    })


def build(files, slot, frontend_only=False):
    dest = BASE / slot
    if slot not in ("release-a", "release-b"):
        raise ValueError(slot)
    if dest.exists():
        shutil.rmtree(dest)
    for key, value in files.items():
        path = dest / key
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(value.encode())
        if path.suffix == ".py":
            compile(value, key, "exec")
    if not frontend_only:
        run(PY, "-X", "utf8", "-c", "import discord_bot.__main__, boredom.collect", cwd=dest)
    modules = BASE / "ssd/activity/node_modules"
    licenses = "\n".join(p.read_text(encoding="utf8")
                         for p in sorted(modules.glob("@fontsource/*/LICENSE")))
    activity = dest / "activity"
    (activity / "index.html").read_text(encoding="utf8")
    run(modules / "@esbuild/win32-x64/esbuild.exe", "app.js", "style.css",
        "--bundle", "--loader:.woff2=file", "--format=esm", "--minify",
        "--target=es2020", "--outdir=dist", cwd=activity,
        env=dict(os.environ, NODE_PATH=str(modules)))
    css = activity / "dist/style.css"
    with css.open("ab") as out:
        out.write(f"\n/* {licenses} */\n".encode())
    for path in (css, activity / "dist/app.js"):
        path.with_suffix(path.suffix + ".gz").write_bytes(gzip.compress(path.read_bytes()))
    if frontend_only:
        return
    run(modules / "@esbuild/win32-x64/esbuild.exe", "worker/src/index.ts",
        "--bundle", "--format=esm", "--outfile=worker/check.js", cwd=dest,
        env=dict(os.environ, NODE_PATH=str(BASE / "ssd/worker/node_modules")))


def publish_activity(slot, current):
    source = BASE / slot / "activity"
    target = BASE / current / "activity"
    for path in [*source.joinpath("dist").iterdir(), source / "index.html"]:
        dest = target / path.relative_to(source)
        tmp = dest.with_suffix(".new")
        shutil.copyfile(path, tmp)
        tmp.replace(dest)
    (target / ".release").touch()


def publish_worker(files):
    # Wrangler watches this directory and keeps its original local D1 state.
    folder = BASE / "worker"
    folder.mkdir(exist_ok=True)
    shutil.copyfile(ROOT / "worker/wrangler.jsonc", folder / "wrangler.jsonc")
    for key, value in files.items():
        if key.startswith("worker/src/"):
            path = BASE / key
            if not path.exists() or path.read_bytes() != value.encode():
                path.parent.mkdir(parents=True, exist_ok=True)
                tmp = path.with_suffix(".tmp")
                tmp.write_bytes(value.encode())
                tmp.replace(path)
    for path in (folder / "src").rglob("*"):
        if path.is_file() and path.relative_to(BASE).as_posix() not in files:
            path.unlink()


def save(state):
    tmp = STATE.with_suffix(".tmp")
    tmp.write_bytes(gzip.compress(json.dumps(state).encode(), compresslevel=1))
    tmp.replace(STATE)


def load():
    return json.loads(gzip.decompress(STATE.read_bytes())) if STATE.exists() else {}


def watch(activate):
    state = load()
    previous = processed = None
    while True:
        try:
            snapshot = scan()
            if snapshot != previous:
                previous = snapshot
                changed = time.monotonic()
            elif snapshot != processed and time.monotonic() - changed >= 2:
                new = candidate(snapshot, state)
                diff = sorted(k for k in new["live"].keys() | state["live"].keys()
                              if new["live"].get(k) != state["live"].get(k))
                new["slot"] = state["slot"]
                if diff:
                    logging.info("Building %s", ", ".join(diff))
                    slot = "release-b" if state["slot"] == "release-a" else "release-a"
                    frontend_only = all(k.startswith("activity/") for k in diff)
                    build(new["live"], slot, frontend_only)
                    if scan() != snapshot:
                        continue
                    if frontend_only:
                        publish_activity(slot, state["slot"])
                    elif any(not k.startswith("worker/") for k in diff):
                        activate(slot)
                        new["slot"] = slot
                    if any(k.startswith("worker/") for k in diff):
                        publish_worker(new["live"])
                    logging.info("Deployed %s", ", ".join(diff))
                save(new)
                state = new
                processed = snapshot
        except (ValueError, SyntaxError, RuntimeError):
            logging.exception("Deployment rejected")
            processed = previous
        except Exception:
            logging.exception("Watcher retrying")
            time.sleep(5)
        time.sleep(1)


if __name__ == "__main__" and not STATE.exists():
    state = candidate(scan(), {})
    state["slot"] = "release-a"
    build(state["live"], state["slot"])
    publish_worker(state["live"])
    save(state)
