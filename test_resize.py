"""Exercise the input loop with a real terminal and deterministic resizes."""

import io
import os
import pty
import signal
import termios
import unittest
from unittest.mock import patch

from boredom.__main__ import run
from boredom.app import App


class ResizeTests(unittest.TestCase):
    def test_hidden_menu_ignores_input_until_restored(self):
        master, slave = pty.openpty()
        self.addCleanup(os.close, master)
        self.addCleanup(os.close, slave)
        for sig in (signal.SIGTERM, signal.SIGHUP):
            self.addCleanup(signal.signal, sig, signal.getsignal(sig))
        app = App("river-17")
        termios.tcsetwinsize(slave, (24, 80))
        events = iter([
            ((16, 45), b"1"),  # Shrink while waiting for input.
            ((16, 45), b"2"),  # Only the resize prompt is visible.
            ((24, 80), b""),
            ((24, 80), b"3"),
            ((16, 45), b""),
            ((16, 45), b"\x03"),
        ])

        def select_input(*_):
            size, data = next(events)
            termios.tcsetwinsize(slave, size)
            if data:
                os.write(master, data)
            return ([slave] if data else []), [], []

        with (
            os.fdopen(slave, closefd=False) as terminal,
            patch("sys.stdin", terminal),
            patch("sys.stdout", io.StringIO()),
            patch("select.select", select_input),
            patch.dict(os.environ, TERM="xterm-256color"),
        ):
            run(app)
        self.assertEqual(list(app.games), ["circuit"])
        self.assertFalse(app.running)
