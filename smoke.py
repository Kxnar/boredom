"""Smoke-test the installed archive in a disposable pseudo-terminal."""

import os
import pty
import re
import select
import subprocess
import tempfile
import termios
import time

from boredom.app import App
from boredom.games import GAMES
from boredom.settings import PUBLIC


def check():
    master, slave = pty.openpty()
    termios.tcsetwinsize(slave, (42, 151))
    old = termios.tcgetattr(slave)
    with tempfile.TemporaryDirectory() as td:
        env = dict(os.environ, XDG_CONFIG_HOME=td, TERM="xterm-256color")
        proc = subprocess.Popen(
            ["boredom", "wordle", "--seed", "tea-67"],
            stdin=slave,
            stdout=slave,
            stderr=slave,
            cwd=td,
            env=env,
        )

        def wait_for(expected, timeout=2):
            end = time.monotonic() + timeout
            out = b""
            while time.monotonic() < end:
                if select.select([master], [], [], 0.05)[0]:
                    out += os.read(master, 65536)
                    text = re.sub(rb"\x1b\[[0-9;?]*[a-zA-Z]", b"", out).decode(
                        "utf8", "replace"
                    )
                    if expected in text:
                        return out
            raise AssertionError((expected, out[-500:]))

        def send(code):
            os.write(master, code.encode())

        def click(screen, key):
            x, y = next(xy for xy, action in screen.hits.items() if action == key)
            send(f"\033[<0;{x + 1};{y + 1}M\033[<0;{x + 1};{y + 1}m")

        try:
            wait_for("tea-67")
            s = App("tea-67", "five", shared=True)
            s.game.options["keyboard"] = True
            s = s.draw(151, 42)
            for k in [*"slant", "enter"]:
                click(s, k)
            first = wait_for("guess 1/6")
            assert b"[T]" in first and b"48;2;255;196;92m" in first
            send("price\r")
            second = wait_for("guess 2/6")
            assert b"48;2;131;214;145m C " in second
            send("#")
            wait_for("boredom five --seed tea-67")
            send("office-7\r")
            wait_for("office-7")
            send("\x14")
            wait_for("choose pieces")
            send("\x1b[B\r")
            wait_for("✓ Caelus")
            send("\x1b")
            wait_for("office-7")
            send("Q")
            wait_for("Binairo+")
            termios.tcsetwinsize(slave, (24, 80))
            wait_for("office-7")
            for i, kind in enumerate(PUBLIC):
                name = GAMES[kind][0]
                send(str((i + 1) % 10))
                wait_for(name if kind != "five" else "guess 0/6")
                typing = kind in ("five", "ladder", "link")
                send("I" if typing else "i")
                # Every starting position offers a question above the footer.
                wait_for("?")
                send("`")
                wait_for("Settings")
                send("`")
                wait_for("office-7")
                send("?")
                wait_for("Ctrl-T")
                send("\x1b")
                wait_for("office-7")
                send("Q" if typing else "q")
                wait_for("q quit")
            send("5")
            wait_for("Mini Sudoku")
            send("`")
            wait_for("Settings")
            menu = App("office-7", "sudoku", shared=True)
            menu.key("`")
            click(menu.draw(80, 24), ("setting", 0, 1))
            wait_for("Hard")
            send("\x1b[B\x1b[D")
            wait_for("4 × 4")
            send("`")
            wait_for("office-7.000040000")
            send("#")
            wait_for("boredom sudoku --seed office-7.000040000")
            send("\x1b")
            wait_for("Mini Sudoku")
            send("q")
            wait_for("q quit")
            send("q")
            wait_for("Leave boredom?")
            send("n")
            wait_for("q quit")
            termios.tcsetwinsize(slave, (16, 45))
            wait_for("needs 52")
            send("\x03")
            assert proc.wait(timeout=2) == 0
            assert old == termios.tcgetattr(slave)
            print(
                "Installed archive passed: all games, SGR mouse, keyboard, colours, shared seed, theme, resizing and terminal restoration"
            )
        finally:
            if proc.poll() is None:
                proc.terminate()
                proc.wait(timeout=2)
            os.close(slave)
            os.close(master)


if __name__ == "__main__":
    check()
