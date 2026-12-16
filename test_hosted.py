"""Daily SSH play, including the real PTY and private fd 3 protocol."""

import json
import os
import re
import select
import socket
import subprocess
import sys
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from boredom import settings
from boredom.__main__ import Control
from boredom.app import App
from boredom.games import GAMES, Game
from boredom.hosted import HostedApp
from test_boredom import finish, submit

DAY = "2026-12-15"
SEED = "091acdf23456" * 2
ATTEMPT = "d95d8859-9b13-4b8b-8fa5-974564588c16"
SIZES = [(52, 22), (80, 24)]
START = 1797300000000


def snapshot():
    return {
        "alias": "amber-7f32",
        "day": DAY,
        "as_of_ms": START,
        "attempts": {},
        "boards": {k: {"top": [], "me": None} for k in ("overall", *settings.PUBLIC)},
        "stats": {
            "played": 0,
            "won": 0,
            "streak": 0,
            "longest_streak": 0,
            "sweeps": 0,
            "games": {},
        },
    }


def init(snap):
    return {"type": "init", "day": DAY, "seed": SEED, "snapshot": snap}


def start(kind, mode="ranked"):
    return {
        "type": "start",
        "game": kind,
        "mode": mode,
        "started_at_ms": START,
        "attempt_id": ATTEMPT,
    }


def row(rank):
    return {
        "rank": rank,
        "alias": f"sage-{rank:04d}",
        "solved": 5,
        "elapsed_ms": 65000,
        "guesses": 4,
    }


def render(app, size):
    screen = app.draw(*size)
    return "\n".join("".join(cell[0] for cell in line) for line in screen.rows)


class Daily(unittest.TestCase):
    def setUp(self):
        self.messages = []
        self.app = HostedApp(self.messages.append)
        self.app.receive(init(snapshot()))

    def select(self, kind):
        self.app.open(kind)
        self.app.after_draw()
        self.assertEqual(self.messages.pop(), {"type": "ready", "game": kind})

    def authorize(self, kind):
        self.select(kind)
        self.app.receive(start(kind))
        return self.app.game

    def screens(self, expected):
        for size in SIZES:
            content = render(self.app, size)
            self.assertIn(expected, content)
            self.assertNotIn(SEED, content)
            self.assertNotIn(SEED, self.app.draw(*size).ansi())
            self.assertNotIn("share", content.lower())

    def test_all_wins_exactly_once(self):
        for kind in settings.PUBLIC:
            with self.subTest(kind=kind):
                game = self.authorize(kind)
                self.screens("Ranked")
                for size in SIZES:
                    hits = set(self.app.draw(*size).hits.values())
                    if not game.typing:
                        self.assertTrue(set(range(game.n**2)) <= hits)
                    self.assertFalse({"#", "hint", "reset"} & hits)
                finish(game)
                game.validate(True)
                game.finish("lost", "Duplicate")
                self.assertEqual(game.outcome, "won")
                self.assertEqual(
                    self.messages,
                    [
                        {
                            "type": "finish",
                            "game": kind,
                            "attempt_id": ATTEMPT,
                            "status": "won",
                            "guesses": 1 if kind == "five" else None,
                            "feedback": "22222" if kind == "five" else None,
                        }
                    ],
                )
                self.messages.clear()
                self.screens("Saving ranked result")
                self.app.key("esc")

    def test_five_loss_and_unsaved_result(self):
        g = self.authorize("five")
        for _ in range(6):
            submit(g, "SLANT" if g.answer != "SLANT" else "CRANE")
        self.assertEqual(g.outcome, "lost")
        self.assertEqual(
            self.messages,
            [
                {
                    "type": "finish",
                    "game": "five",
                    "attempt_id": ATTEMPT,
                    "status": "lost",
                    "guesses": 6,
                    "feedback": None,
                }
            ],
        )
        result = {
            "type": "result",
            "game": "five",
            "attempt_id": "stale",
            "saved": False,
            "snapshot": None,
            "message": SEED,
            "elapsed_ms": 12345,
        }
        self.app.receive(result)
        self.screens("Saving ranked result")
        self.app.receive(result | {"attempt_id": ATTEMPT})
        self.screens("Result not saved")
        self.app.key("esc")
        self.screens("Result not saved")

    def test_mouse_release_dead_end_and_undo(self):
        g = self.authorize("fusion")
        g.board = [2, 2, 0, 8] + [0] * 12
        self.app.mouse(0, 0, False)
        self.app.mouse(1, 0, True)
        self.assertIn("No merges", g.note)
        self.assertIsNone(g.outcome)
        self.assertFalse(self.messages)
        self.app.key("u")
        self.assertEqual(g.board[:2], [2, 2])
        g.board[3] = 0
        self.app.mouse(0, 0, False)
        self.app.mouse(1, 0, True)
        self.assertEqual(len(self.messages), 1)
        self.assertEqual(g.outcome, "won")

    def test_stroke_and_auto_validation(self):
        g = self.authorize("sudoku")
        self.app.key("m")
        self.app.key("1")
        self.assertIn(1, g.pencil[g.pos])
        self.app.key("m")
        g.board = list(g.solution)
        g.board[g.pos] = 0
        key = str(g.solution[g.pos])
        for phase in (1, 2, 3):
            self.app.keyboard(key, phase)
        self.assertEqual(len(self.messages), 1)
        self.assertEqual(g.outcome, "won")

    def test_fixed_profiles_and_local_customization(self):
        custom = {
            kind: settings.defaults(kind)
            | {"difficulty": "Hard", "size": settings.SIZES[kind][-1]}
            for kind in settings.PUBLIC
        }
        custom["five"]["attempts"] = 8
        with patch("boredom.settings.preferences", return_value=custom):
            local = App(SEED, "five")
            self.assertEqual((local.game.n, local.game.attempts), (6, 8))
            local.key("#")
            self.assertIn(SEED, render(local, (80, 24)))
            other = HostedApp(lambda msg: None)
            other.receive(init(snapshot()))
            for kind in settings.PUBLIC:
                first = self.authorize(kind)
                other.open(kind)
                other.after_draw()
                other.receive(start(kind))
                second = other.game
                self.assertEqual(first.n, settings.SEED_SIZES[kind][0])
                self.assertFalse(second.hard)
                self.assertEqual(second.attempts, 6)
                for attr in (
                    "board",
                    "answer",
                    "solution",
                    "labels",
                    "regions",
                    "links",
                    "walls",
                ):
                    self.assertEqual(
                        getattr(first, attr, None), getattr(second, attr, None)
                    )

    def test_wait_retry_and_practice(self):
        a = self.app
        a.key("7")
        self.screens("Starting Five")
        self.assertEqual(self.messages, [])
        a.after_draw()
        a.after_draw()
        self.assertEqual(self.messages, [{"type": "ready", "game": "five"}])
        hidden = a.pending
        for key in (
            "#",
            "?",
            "esc",
            "theme",
            "new",
            "reset",
            "`",
            "p",
            "l",
            "enter",
            "1",
        ):
            a.keyboard(key, 1)
            a.mouse(key, 0, False)
        a.receive(start("crowns"))
        self.screens("Starting Five")
        self.assertIsNone(a.game)
        self.assertFalse(hidden.entry)
        a.receive(start("five", "error") | {"message": SEED})
        self.screens("retry")
        a.key("enter")
        a.after_draw()
        self.assertIs(a.pending, hidden)
        self.assertEqual(self.messages, [{"type": "ready", "game": "five"}] * 2)
        a.receive(start("five", "error"))
        a.key("p")
        self.screens("Practice")
        self.assertNotEqual(a.game.seed, hidden.seed)
        self.assertNotEqual(a.game.answer, hidden.answer)
        finish(a.game)
        a.key("enter")
        self.assertFalse(a.game.done)
        self.assertEqual(len(self.messages), 2)
        a.key("esc")
        self.select("five")
        a.receive(start("five", "error"))
        a.key("esc")
        self.screens("Daily")
        self.assertIsNone(a.pending)

    def test_no_snapshot_or_attempt_already_spent(self):
        snap = snapshot()
        snap["attempts"]["five"] = {"status": "lost", "guesses": 6, "elapsed_ms": 60000}
        for state in (None, snap):
            a = self.app = HostedApp(self.messages.append)
            a.receive(init(state))
            self.screens("6/6" if state else "practice only")
            self.select("five")
            a.receive({"type": "start", "mode": "practice", "game": "five"})
            self.screens("Practice")
            self.assertNotEqual(a.game.seed, SEED)
            finish(a.game)
            a.key("esc")
            a.key("7")
            a.key("enter")
            finish(a.game)
            a.key("n")
            self.assertFalse(a.game.done)
            self.assertEqual(a.seed, SEED)
            self.assertEqual(self.messages, [])

    def test_practice_independent_of_active_ranked_board(self):
        a = self.app
        g = self.authorize("circuit")
        a.key("esc")
        a.key("f")
        self.screens("Practice")
        self.assertFalse(a.ranked)
        practice = a.game
        a.key("reset")
        self.assertEqual(a.game.seed, practice.seed)
        self.assertIsNot(a.game, practice)
        finish(a.game)
        a.key("esc")
        a.key("enter")
        self.assertIs(g, a.game)
        self.assertEqual(self.messages, [])
        finish(g)
        self.assertEqual(len(self.messages), 1)
        for k in ("n", "new", "r", "reset", "#"):
            a.key(k)
            self.assertIs(g, a.game)
            self.assertIsNone(a.modal)
        self.screens("Saving ranked result")

    def test_restricted_controls_and_overlays(self):
        a = self.app
        for key in ("n", "d", "s", "#", "new", "copy"):
            a.key(key)
            self.screens("Daily")
            self.assertIsNone(a.modal)
        for kind in ("five", "binary"):
            g = self.authorize(kind)
            for key in ("#", "new", "reset", "hint", "I", "copy"):
                a.key(key)
                self.assertFalse(a.modal or g.note)
            if kind == "five":
                for k in "plins":
                    a.key(k)
                self.assertEqual(g.entry, "PLINS")
            else:
                for k in ("s", "n", "r", "i"):
                    a.key(k)
                    self.assertFalse(a.modal or g.note)
            a.key("?")
            self.screens("Ctrl-T")
            for key in ("i", "I", "hint", "reset", "r", "#"):
                a.key(key)
                self.assertEqual(a.modal, "?")
            a.key("esc")
            a.key("`")
            self.screens("Settings")
            self.assertTrue(
                all(k not in settings.PUZZLE for k, *_ in a.settings_fields())
            )
            a.key("r")
            self.assertEqual(a.modal, "settings")
            with patch("boredom.settings.save") as save:
                a.key("right")
                a.key("`")
                save.assert_not_called()
            self.assertIs(g, a.game)
            a.key("theme")
            self.screens("choose a palette")
            a.key("esc")
            a.key("esc")
        a.key("q")
        self.screens("forfeited")

    def test_authoritative_time_across_help_dashboard_and_other_games(self):
        a = self.app
        with patch("boredom.hosted.time.time_ns", return_value=START * 10**6) as clock:
            g = self.authorize("binary")
            a.key("?")
            clock.return_value += 11 * 10**9
            a.tick()
            self.assertEqual(g.elapsed, 11)
            a.key("esc")
            a.key("esc")
            self.authorize("circuit")
            a.key("esc")
            clock.return_value += 52 * 10**9
            a.key("1")
            self.assertIs(g, a.game)
            self.screens("01:03")
            self.assertFalse(self.messages)
            finish(g)
            a.key("esc")
            snap = snapshot()
            snap["boards"]["binary"]["me"] = row(42)
            snap["attempts"]["binary"] = {
                "status": "won",
                "elapsed_ms": 65000,
                "guesses": None,
            }
            a.receive(
                {
                    "type": "result",
                    "game": "binary",
                    "saved": True,
                    "attempt_id": ATTEMPT,
                    "elapsed_ms": 65000,
                    "snapshot": snap,
                }
            )
            self.screens("1/7 solved")
            a.key("1")
            self.screens("Official time 01:05 · rank #42")
            a.key("enter")
            self.screens("Practice")
            finish(a.game)
            self.assertEqual(len(self.messages), 1)

    def test_rankings_and_statistics(self):
        a = self.app
        a.key("p")
        self.screens("Success rate")
        a.key("esc")
        a.key("l")
        self.screens("No solves yet")
        a.snapshot["boards"]["five"] = {
            "top": [row(i) for i in range(1, 11)],
            "me": row(28),
        }
        a.key("left")
        for text in (
            "Five",
            "sage-0001",
            "sage-0010",
            "sage-0028",
            "4/6   90",
            "02:00:00 UTC",
        ):
            self.screens(text)
        for kind in ("overall", *settings.PUBLIC):
            a.key("right")
            self.screens("Overall" if kind == "overall" else GAMES[kind][0])
        a.key("esc")
        a.snapshot["stats"].update(
            played=126,
            won=109,
            streak=8,
            longest_streak=19,
            sweeps=6,
            games={"five": {"best_ms": 31000, "avg_ms": 64000}},
        )
        a.key("p")
        for text in (
            "amber-7f32",
            "86.5%",
            "8 days",
            "19 days",
            "00:31",
            "01:04",
            "Updated",
        ):
            self.screens(text)
        self.assertFalse(self.messages)


@unittest.skipUnless(os.name == "posix", "SSH transport requires POSIX descriptors and a PTY")
class Transport(unittest.TestCase):
    def test_partial_writes_fragmented_reads_and_eof(self):
        parent, child = socket.socketpair()
        with parent, child:
            channel = Control(child.fileno())
            parent.settimeout(2)
            parent.sendall(b'{"type":"st')
            self.assertEqual(list(channel.read()), [])
            parent.sendall(b'art"}\n{"type":"result"}\n')
            self.assertEqual(
                list(channel.read()), [{"type": "start"}, {"type": "result"}]
            )
            write = os.write
            calls = 0

            def partial(fd, data):
                nonlocal calls
                calls += 1
                if calls == 2:
                    raise BlockingIOError
                return write(fd, data[:3])

            with patch("boredom.__main__.os.write", partial):
                channel.send({"type": "ready", "game": "sudoku"})
                self.assertTrue(channel.outgoing)
                channel.flush()
            with parent.makefile("rb") as stream:
                self.assertEqual(
                    json.loads(stream.readline()), {"type": "ready", "game": "sudoku"}
                )
            parent.shutdown(socket.SHUT_WR)
            with self.assertRaises(EOFError):
                list(channel.read())

    def test_terminal_session(self):
        import pty
        import termios

        master, slave = pty.openpty()
        self.addCleanup(os.close, master)
        self.addCleanup(os.close, slave)
        termios.tcsetwinsize(slave, (22, 52))
        original = termios.tcgetattr(slave)
        parent, child = socket.socketpair()
        self.addCleanup(parent.close)
        parent.settimeout(3)
        with child:
            proc = subprocess.Popen(
                [
                    sys.executable,
                    "-B",
                    "-c",
                    f"import os; os.dup2({child.fileno()}, 3); from boredom.__main__ import main; main()",
                    "--hosted",
                ],
                cwd=Path(__file__).parent,
                stdin=slave,
                stdout=slave,
                stderr=slave,
                pass_fds=(child.fileno(),),
            )
        self.addCleanup(proc.wait, timeout=3)
        self.addCleanup(proc.kill)
        stream = parent.makefile("rb")
        self.addCleanup(stream.close)

        def wait_for(expected):
            out = b""
            deadline = time.monotonic() + 3
            while time.monotonic() < deadline:
                if select.select([master], [], [], 0.05)[0]:
                    out += os.read(master, 65536)
                    self.assertNotIn(SEED.encode(), out)
                    plain = re.sub(rb"\033\[[0-9;?<>]*[a-zA-Z]", b"", out).decode(
                        "utf8", "replace"
                    )
                    if expected in plain:
                        return
            self.fail((expected, out[-400:]))

        def send(msg):
            data = json.dumps(msg).encode() + b"\n"
            parent.sendall(data[:6])
            parent.sendall(data[6:])

        wait_for("Connecting")
        send(init(snapshot()))
        wait_for("Daily")
        os.write(master, b"7zzzzz\r")
        wait_for("Starting Five")
        self.assertEqual(
            json.loads(stream.readline()), {"type": "ready", "game": "five"}
        )
        # These would enter a guess, open help, or return home on a live board.
        os.write(master, b"slant\r?Q\x1b[<0;10;10M")
        termios.tcsetwinsize(slave, (24, 80))
        wait_for("Starting Five")
        send(start("five") | {"started_at_ms": time.time_ns() // 10**6})
        wait_for("guess 0/6")
        answer = Game("five", SEED).answer.lower()
        os.write(master, answer.encode() + b"\r")
        self.assertEqual(
            json.loads(stream.readline()),
            {
                "type": "finish",
                "game": "five",
                "attempt_id": ATTEMPT,
                "status": "won",
                "guesses": 1,
                "feedback": "22222",
            },
        )
        snap = snapshot()
        snap["boards"]["five"]["me"] = row(23)
        send(
            {
                "type": "result",
                "game": "five",
                "attempt_id": ATTEMPT,
                "saved": True,
                "elapsed_ms": 61000,
                "snapshot": snap,
                "message": "",
            }
        )
        wait_for("Official time 01:01 · rank #23")
        os.write(master, b"\x03")
        self.assertEqual(proc.wait(timeout=3), 0)
        self.assertEqual(original, termios.tcgetattr(slave))
