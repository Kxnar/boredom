"""Archive tests use synthetic solutions and a temporary database."""

import os
import sqlite3
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from boredom import archive, collect, wordle
from boredom.games import Game
from boredom.hosted import HostedApp
from boredom.remix import Remix, open_game
from test_boredom import finish, submit
from test_hosted import init, render, snapshot, start

DAY = "2026-12-07"


def samples():
    return {
        "crowns": [1, 3, 0, 2],
        "binary": list(Game("binary", "sample").solution),
        "sudoku": list(Game("sudoku", "sample").solution),
        "fusion": [3, [[0, 1, 3], [1, 4, 5], [4, 5, 10]]],
        "circuit": [0, 1, 2, 5, 4, 3, 6, 7, 8],
        "patches": [3, [[0, 3], [1, 5], [6, 8]]],
        "trails": ["BLUE", "PINK", "AMBER"],
        "link": "River fish",
        "ladder": ["110", "111", "101"],
    }


class History(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.enterContext(
            patch.dict(os.environ, BOREDOM_HISTORY=str(Path(temp.name) / "history.db"))
        )
        self.enterContext(
            patch("boredom.archive.today", return_value=date(2026, 12, 8))
        )
        self.db = sqlite3.connect(archive.database())
        self.addCleanup(self.db.close)
        self.data = samples()
        with (
            patch("boredom.collect.time.sleep"),
            patch(
                "boredom.collect.fetch", side_effect=lambda kind, day: self.data[kind]
            ),
        ):
            self.assertEqual(collect.update(self.db, archive.today(), 2), 0)

    def test_historical_five_dates(self):
        text = "# header\nPLANT 2 06/21/21\nBERRY 1b 06/20/21@\nSMILE 1a 06/20/21\nLIVES 0 06/19/21"
        through = date(2021, 6, 20)
        with patch(
            "boredom.wordle.subprocess.check_output", return_value=text.encode()
        ) as fetch:
            self.assertEqual(wordle.update(self.db, through), 2)
            self.assertEqual(wordle.update(self.db, through), 0)
            fetch.assert_called_once()
        self.assertEqual(wordle.dates(), ["2021-06-19", "2021-06-20"])
        self.assertEqual(wordle.game("2021-06-20", "x").answer, "BERRY")
        with self.assertRaises(ValueError):
            wordle.parse("PLANT 3 06/21/21", through)
        with self.assertRaises(ValueError):
            wordle.game("2021-06-21", "x")

    def test_current_day_is_private_and_collection_skips_existing(self):
        self.assertEqual(set(archive.calendar_days()), {DAY})
        with self.assertRaises(ValueError):
            open_game("2026-12-08", "binary")
        with self.assertRaises(ValueError):
            open_game("2026-12-09", "binary")
        with patch("boredom.collect.fetch") as fetch:
            self.assertEqual(collect.update(self.db, archive.today(), 2), 0)
            fetch.assert_not_called()
        with patch("boredom.archive.today", return_value=date(2026, 12, 9)):
            self.assertIsNotNone(archive.lookup("2026-12-08", "binary"))

    def test_missing_row_retries_only_that_game(self):
        with self.db:
            self.db.execute("DELETE FROM answers WHERE kind='link' AND day=?", (DAY,))
        self.assertNotIn("link", archive.calendar_days()[DAY])
        with (
            patch("boredom.collect.fetch", return_value="Test") as fetch,
            patch("boredom.collect.time.sleep"),
        ):
            collect.update(self.db, archive.today(), 2)
            fetch.assert_called_once_with("link", date.fromisoformat(DAY))
        self.assertEqual(archive.lookup(DAY, "link"), "Test")

    def test_all_clients_can_use_the_same_solution(self):
        for kind, value in self.data.items():
            with self.subTest(kind=kind):
                game = open_game(DAY, kind)
                self.assertEqual(vars(game), vars(Remix(kind, DAY, value)))
                if kind == "link":
                    submit(game, value.lower())
                elif kind == "ladder":
                    for word in value:
                        submit(game, word)
                else:
                    finish(game)
                self.assertEqual(game.outcome, "won")

    def test_hidden_category_and_limited_guesses(self):
        g = open_game(DAY, "link")
        self.assertNotIn("RIVER", g.prompt()[0])
        submit(g, "i")
        submit(g, "i")
        self.assertEqual(g.guesses, ["I"])
        self.assertIn("I", g.prompt()[0])
        for letter in "abcdgjkl":
            submit(g, letter)
        self.assertEqual(g.outcome, "lost")
        self.assertEqual(g.prompt()[0], "RIVER FISH")

    def test_larger_binary_grid(self):
        solution = Game("binary", "sample", {"size": 8}).solution
        rows = " ".join(
            f"Row {i + 1} "
            + " ".join("sun" if v == 1 else "moon" for v in solution[i * 8 : i * 8 + 8])
            for i in range(8)
        )
        data = collect.parse(
            "binary",
            archive.FIRST["binary"],
            "LinkedIn Tango 1 answer, 8 October 2024 an 8x8 grid " + rows + " End",
        )
        g = Remix("binary", DAY, data)
        self.assertEqual(g.n, 8)
        finish(g)
        self.assertEqual(g.outcome, "won")

    def test_ssh_click_replay_restart_and_return_to_ranked(self):
        events = []
        app = HostedApp(events.append)
        app.receive(init(snapshot()))
        app.open("binary")
        app.after_draw()
        app.receive(start("binary"))
        ranked = app.game
        app.key("esc")
        events.clear()
        for action in ("a", ("day", DAY), ("puzzle", 0)):
            self.assertIn(action, app.draw(52, 22).hits.values())
            app.mouse(action, 0, False)
        self.assertIn("Remix", render(app, (52, 22)))
        self.assertFalse(app.ranked)
        board = app.game.board.copy()
        finish(app.game)
        self.assertTrue(app.game.done)
        app.key("reset")
        self.assertEqual(app.game.board, board)
        for _ in range(3):
            app.key("esc")
        app.key("1")
        self.assertIs(app.game, ranked)
        self.assertEqual(events, [])

    def test_known_gap_does_not_duplicate_or_renumber(self):
        with (
            patch("boredom.collect.fetch", return_value="test") as fetch,
            patch("boredom.collect.time.sleep"),
        ):
            self.assertEqual(collect.update(self.db, date(2024, 5, 14), 2), 0)
        calls = {call.args for call in fetch.call_args_list}
        self.assertNotIn(("ladder", date(2024, 5, 13)), calls)
        self.assertIn(("ladder", date(2024, 5, 14)), calls)
        self.assertEqual(set(archive.calendar_days()["2024-05-13"]), {"link", "crowns"})

    def test_parser_checks_number_date_and_solution(self):
        day = date(2024, 5, 1)
        header = "LinkedIn Queens 1 answer, 1 May 2024 a 4x4 grid "
        rows = " ".join(f"Row {r} 👑 Column {c}" for r, c in enumerate((2, 4, 1, 3), 1))
        self.assertEqual(collect.parse("crowns", day, header + rows), [1, 3, 0, 2])
        for bad in (
            header.replace("1 May", "2 May") + rows,
            header + rows[:-1],
            header.replace("Queens 1", "Queens 11") + rows,
        ):
            with self.assertRaises(ValueError):
                collect.parse("crowns", day, bad)
        self.assertEqual(
            collect.parse(
                "ladder",
                day,
                "LinkedIn Crossclimb 1 answer, 1 May 2024 : Top to bottom: 110, 111, 101 . Clues: omitted",
            ),
            self.data["ladder"],
        )
        self.assertEqual(
            collect.parse(
                "link",
                day,
                "LinkedIn Pinpoint 1 answer, 1 May 2024 : Hidden phrase\U000e0067 . Clues: omitted",
            ),
            "Hidden phrase",
        )
