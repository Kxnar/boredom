"""Regression tests for SSH startup import footprint and lazy-loaded paths."""

import json
import os
import re
import select
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent

FORBIDDEN_ON_HOSTED_STARTUP = (
    "cairo",
    "sqlite3",
    "zoneinfo",
    "calendar",
    "argparse",
    "secrets",
    "subprocess",
    "textwrap",
    "boredom.foot",
    "boredom.hints",
    "boredom.archive",
    "boredom.remix",
)


def run_python(code, *, env=None):
    merged = os.environ.copy()
    merged.setdefault("TERM", "xterm-256color")
    merged.pop("TMUX", None)
    if env:
        merged.update(env)
    return subprocess.run(
        [sys.executable, "-B", "-c", code],
        cwd=ROOT,
        env=merged,
        capture_output=True,
        text=True,
        check=False,
    )


class StartupFootprintTests(unittest.TestCase):
    def test_hosted_startup_omits_unused_heavy_modules(self):
        script = f"""
import json, sys
import boredom.__main__
import boredom.hosted

app = boredom.hosted.HostedApp(lambda msg: None)
app.draw(80, 24).ansi()
app.receive({{
    "type": "init",
    "day": "2026-12-15",
    "seed": "091acdf23456091acdf23456",
    "snapshot": {{
        "alias": "amber-7f32",
        "day": "2026-12-15",
        "as_of_ms": 1797300000000,
        "attempts": {{}},
        "boards": {{}},
        "stats": {{"played": 0, "won": 0, "streak": 0, "longest_streak": 0, "sweeps": 0, "games": {{}}}},
    }},
}})
frame = app.draw(80, 24).ansi()
assert "Daily" in frame
loaded = sorted(m for m in {FORBIDDEN_ON_HOSTED_STARTUP!r} if m in sys.modules)
print(json.dumps(loaded))
"""
        res = run_python(script)
        self.assertEqual(res.returncode, 0, res.stderr)
        loaded = json.loads(res.stdout)
        self.assertEqual(loaded, [], f"Unexpected modules imported on hosted startup: {loaded}")

    @unittest.skipUnless(os.name == "posix", "POSIX PTY required for terminal_size and --hosted")
    def test_hosted_cli_fast_path_skips_argparse_and_foot(self):
        import pty
        import termios

        master, slave = pty.openpty()
        self.addCleanup(os.close, master)
        self.addCleanup(os.close, slave)
        termios.tcsetwinsize(slave, (24, 80))
        parent, child = socket.socketpair()
        self.addCleanup(parent.close)

        with tempfile.TemporaryDirectory() as td:
            report = Path(td) / "loaded.json"
            wrapper = (
                "import atexit, json, os, sys; "
                f"os.dup2({child.fileno()}, 3); "
                "from boredom.__main__ import main; "
                f"atexit.register(lambda: open({str(report)!r}, 'w').write("
                f"json.dumps(sorted(m for m in {FORBIDDEN_ON_HOSTED_STARTUP!r} if m in sys.modules)))); "
                "main()"
            )
            env = os.environ.copy()
            env["TERM"] = "xterm-256color"
            env.pop("TMUX", None)
            with child:
                proc = subprocess.Popen(
                    [sys.executable, "-B", "-c", wrapper, "--hosted"],
                    cwd=ROOT,
                    env=env,
                    stdin=slave,
                    stdout=slave,
                    stderr=slave,
                    pass_fds=(child.fileno(),),
                )
            self.addCleanup(proc.wait, timeout=3)
            self.addCleanup(proc.kill)

            def wait_for(expected):
                out = b""
                deadline = time.monotonic() + 3
                while time.monotonic() < deadline:
                    if select.select([master], [], [], 0.05)[0]:
                        out += os.read(master, 65536)
                        plain = re.sub(rb"\033\[[0-9;?<>]*[a-zA-Z]", b"", out).decode(
                            "utf8", "replace"
                        )
                        if expected in plain:
                            return
                self.fail((expected, out[-400:]))

            wait_for("Connecting")
            init_msg = {
                "type": "init",
                "day": "2026-12-15",
                "seed": "091acdf23456091acdf23456",
                "snapshot": {
                    "alias": "amber-7f32",
                    "day": "2026-12-15",
                    "as_of_ms": 1797300000000,
                    "attempts": {},
                    "boards": {},
                    "stats": {
                        "played": 0,
                        "won": 0,
                        "streak": 0,
                        "longest_streak": 0,
                        "sweeps": 0,
                        "games": {},
                    },
                },
            }
            parent.sendall(json.dumps(init_msg).encode() + b"\n")
            wait_for("Daily")
            os.write(master, b"\x03")
            self.assertEqual(proc.wait(timeout=3), 0)
            loaded = json.loads(report.read_text())
            self.assertEqual(loaded, [], f"Hosted fast path loaded unused modules: {loaded}")

    @unittest.skipUnless(os.name == "posix", "POSIX ioctl required")
    def test_terminal_size_non_foot_skips_foot_module(self):
        script = """
import json, struct, sys
from unittest.mock import patch
from boredom.__main__ import terminal_size

with patch("fcntl.ioctl", return_value=struct.pack("HHHH", 24, 80, 800, 528)):
    size = terminal_size(0)
assert size == (80, 24, None), size
loaded = [m for m in ("boredom.foot", "cairo") if m in sys.modules]
print(json.dumps(loaded))
"""
        res = run_python(script, env={"TERM": "xterm-256color"})
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(json.loads(res.stdout), [])

    def test_lazy_archive_and_remix_flow(self):
        with tempfile.TemporaryDirectory() as td:
            script = f"""
import sys
from boredom.hosted import HostedApp

app = HostedApp(lambda msg: None)
app.receive({{
    "type": "init",
    "day": "2026-12-15",
    "seed": "091acdf23456091acdf23456",
    "snapshot": None,
}})
assert "boredom.archive" not in sys.modules
assert "boredom.remix" not in sys.modules
assert "calendar" not in sys.modules

app.key("a")
assert app.modal == "archive"
assert "boredom.archive" in sys.modules
cal_screen = app.draw(80, 24)
assert "calendar" in sys.modules
assert "Puzzle archive" in "".join(c[0] for row in cal_screen.rows for c in row)

app.key("enter")
app.draw(80, 24)
app.key("enter")
assert app.game is not None
assert getattr(app.game, "is_remix", False) is True
assert "boredom.remix" in sys.modules
play_screen = app.draw(80, 24)
assert "Archive" in "".join(c[0] for row in play_screen.rows for c in row)
"""
            res = run_python(script, env={"BOREDOM_HISTORY": str(Path(td) / "missing.db")})
            self.assertEqual(res.returncode, 0, res.stderr)

    def test_lazy_hint_loads_hints_module(self):
        with tempfile.TemporaryDirectory() as td:
            script = """
import sys
from boredom.app import App

app = App("tea-1204", "binary", shared=True)
assert "boredom.hints" not in sys.modules
app.hint()
assert "boredom.hints" in sys.modules
assert "\\n" in app.game.note
assert "?" in app.game.note
"""
            res = run_python(script, env={"XDG_CONFIG_HOME": td})
            self.assertEqual(res.returncode, 0, res.stderr)

    def test_lazy_foot_renders_sixel_when_cell_present(self):
        with tempfile.TemporaryDirectory() as td:
            script = """
import sys
from boredom.app import App

app = App("50a78e4c", "binary", shared=True)
app.style = "Text"
app.draw(80, 24).ansi()
assert "boredom.foot" not in sys.modules
assert "cairo" not in sys.modules

try:
    import importlib.util
    has_cairo = importlib.util.find_spec("cairo") is not None
except Exception:
    has_cairo = False

if has_cairo:
    scaled = app.draw(189, 46, (10, 22))
    assert "boredom.foot" in sys.modules
    assert scaled.graphics
    assert "\\033P0;1;0q" in scaled.ansi()
"""
            res = run_python(script, env={"XDG_CONFIG_HOME": td})
            self.assertEqual(res.returncode, 0, res.stderr)

    def test_cli_list_and_argument_validation(self):
        res = subprocess.run(
            [sys.executable, "-B", "-m", "boredom", "--list"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("five", res.stdout)
        self.assertIn("binary", res.stdout)
        self.assertIn("sudoku", res.stdout)

        # Non-TTY check for local game with seed
        res_nontty = subprocess.run(
            [sys.executable, "-B", "-m", "boredom", "five", "--seed", "tea-1204"],
            cwd=ROOT,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(res_nontty.returncode, 2)
        self.assertIn("interactive terminal", res_nontty.stderr)

        # Invalid --hosted combination falls back to argparse error
        res_bad = subprocess.run(
            [sys.executable, "-B", "-m", "boredom", "--hosted", "--list"],
            cwd=ROOT,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(res_bad.returncode, 2)
        self.assertIn("--hosted cannot be combined", res_bad.stderr)

        # Non-TTY --hosted still produces the exact argparse error
        res_hosted_nontty = subprocess.run(
            [sys.executable, "-B", "-m", "boredom", "--hosted"],
            cwd=ROOT,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(res_hosted_nontty.returncode, 2)
        self.assertIn("interactive terminal", res_hosted_nontty.stderr)

    @unittest.skipUnless(os.name == "posix", "POSIX PTY required")
    def test_cli_five_seed_starts_in_pty(self):
        import pty
        import termios

        master, slave = pty.openpty()
        self.addCleanup(os.close, master)
        self.addCleanup(os.close, slave)
        termios.tcsetwinsize(slave, (24, 80))

        with tempfile.TemporaryDirectory() as td:
            env = dict(os.environ, XDG_CONFIG_HOME=td, TERM="xterm-256color")
            proc = subprocess.Popen(
                [sys.executable, "-B", "-m", "boredom", "five", "--seed", "tea-1204"],
                cwd=ROOT,
                env=env,
                stdin=slave,
                stdout=slave,
                stderr=slave,
            )
            self.addCleanup(proc.wait, timeout=3)
            self.addCleanup(proc.kill)

            out = b""
            deadline = time.monotonic() + 3
            found = False
            while time.monotonic() < deadline:
                if select.select([master], [], [], 0.05)[0]:
                    out += os.read(master, 65536)
                    plain = re.sub(rb"\033\[[0-9;?<>]*[a-zA-Z]", b"", out).decode(
                        "utf8", "replace"
                    )
                    if "tea-1204" in plain:
                        found = True
                        break
            self.assertTrue(found, out[-400:])
            os.write(master, b"\x03")
            self.assertEqual(proc.wait(timeout=3), 0)


if __name__ == "__main__":
    unittest.main()
