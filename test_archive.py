"""Archive tests use synthetic solutions and a temporary database."""

import json
import os
import sqlite3
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from boredom import archive, collect, crossclimb, recorded, unscramble, wordle
from boredom.games import Game
from boredom.hosted import HostedApp
from boredom.puzzles import binary_search
from boredom.remix import Remix, open_game
from test_boredom import finish, submit
from test_hosted import init, render, snapshot, start

DAY = "2026-12-07"


def samples():
    def grid(kind):
        g = Game(kind, "sample")
        return dict(
            size=g.n,
            answer=list(g.solution),
            cells=g.board,
            links=[[a, b, v] for (a, b), v in g.links.items()],
        )

    return {
        "crowns": dict(
            size=4,
            answer=[1, 3, 0, 2],
            regions=[0, 0, 0, 1, 0, 1, 1, 1, 2, 2, 3, 3, 2, 2, 3, 3],
        ),
        "binary": grid("binary"),
        "sudoku": grid("sudoku"),
        "fusion": dict(
            size=3,
            answer=[3, [[0, 1, 4], [1, 4, 8], [4, 5, 16]]],
            cells=[2, 2, 0, 0, 4, 8, 0, 0, 0],
        ),
        "circuit": dict(
            size=3,
            answer=[0, 1, 2, 5, 4, 3, 6, 7, 8],
            numbers=[0, 4, 8],
            walls=[[1, 4]],
        ),
        "patches": dict(
            size=3, answer=[3, [[0, 2], [3, 8]]], labels=[[0, 3, ">"], [4, None, ">"]]
        ),
        "trails": dict(
            size=4,
            answer=["BLUE", "PINK", "AMBER"],
            rows=["BLUE", "PINK", "AMBE", "···R"],
            paths=[[0, 1, 2, 3], [4, 5, 6, 7], [8, 9, 10, 11, 15]],
        ),
        "link": dict(
            size=5,
            answer="River fish",
            clues=["Pike", "Trout", "Carp", "Bass", "Salmon"],
        ),
        "ladder": crossclimb.board(
            ["110", "111", "101"], ["Three ones"], "Outer numbers", ["111"]
        ),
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
        self.addCleanup(archive._close_conn)
        self.data = samples()
        with (
            patch("boredom.collect.time.sleep"),
            patch(
                "boredom.collect.fetch", side_effect=lambda kind, day: self.data[kind]
            ),
        ):
            self.assertEqual(collect.update(self.db, archive.today(), 2), 0)

    def test_crossclimb_backfill_keeps_answers_and_rejects_stale_clues(self):
        with self.db:
            self.db.execute(
                "DELETE FROM recorded_boards WHERE kind='ladder' AND day=?", (DAY,)
            )
        self.assertIsNone(archive.lookup(DAY, "ladder"))
        with patch("boredom.collect.fetch", return_value=self.data["ladder"]) as fetch:
            self.assertEqual(collect.update(self.db, archive.today(), 2), 0)
            fetch.assert_called_once_with("ladder", date.fromisoformat(DAY))
        game = open_game(DAY, "ladder")
        self.assertEqual(game.ladder_clue(), "Three ones")
        submit(game, "111")
        self.assertEqual(game.ladder_clue(), "Outer numbers")
        with self.db:
            self.db.execute("UPDATE answers SET value='[]' WHERE kind='ladder'")
        self.assertIsNone(archive.lookup(DAY, "ladder"))

    def test_crossclimb_checks_transcript_and_repeated_ends(self):
        words = ["SAME", "TAME", "TOME", "SOME", "SAME"]
        day = date(2024, 9, 13)
        data = dict(
            name="Crossclimb",
            date=str(day),
            number=136,
            answer=dict(words=words),
            board=dict(
                clues=["First", "Second", "Third"],
                finalClue="<i>Repeat</i> / <em>Repeat</em>",
            ),
        )

        def parse():
            page = '<script type="application/json">' + json.dumps(data) + "</script>"
            return recorded.parse("ladder", day, words, page)

        self.assertEqual(parse()["rungs"][0], ["SAME", "Repeat"])
        for key, bad in (
            ("date", DAY),
            ("number", 137),
            ("answer", {"words": words[::-1]}),
            ("board", {"clues": [], "finalClue": None}),
        ):
            with patch.dict(data, {key: bad}), self.assertRaises(ValueError):
                parse()

    def test_crossclimb_display_order_uses_dated_words(self):
        page = (
            '"datePublished":"2024-05-01T00:00:00Z" '
            "The Crossclimb #1 solution sequence for May 1, 2024 is: Cold, Card, Cord, Ward, Warm."
        )
        words = ["COLD", "CORD", "CARD", "WARD", "WARM"]
        day = date(2024, 5, 1)
        self.assertEqual(crossclimb.starting_order(day, words, page), [2, 1, 3])
        with self.assertRaises(ValueError):
            crossclimb.starting_order(day, words, page.replace("Card", "Cats"))

    def test_recorded_starts_and_constraints(self):
        answer = [1, 2, 1, 2] * 4
        board = dict(givens="S..M" + "." * 12, constraints=["0rx", "3d="])
        solved = dict(cells="SMSM" * 4)
        start = recorded.position("binary", 4, answer, board, solved)
        self.assertEqual(start["links"], [[0, 1, False], [3, 7, True]])
        self.assertEqual(start["cells"], [1, 0, 0, 2] + [0] * 12)
        with self.assertRaises(ValueError):
            recorded.position(
                "binary", 4, answer, board | {"constraints": ["0r="]}, solved
            )
        path = self.data["circuit"]["answer"]
        walls = dict(numbers=[0, 4, 8], wallsX=[3], wallsY=[])
        with self.assertRaises(ValueError):
            recorded.position("circuit", 3, path, walls, {})

    def test_recorded_operators_and_optional_areas(self):
        puzzle = dict(
            size=3,
            cells=[-2, 1, 0, 0, -3, 6, 0, 0, 0],
            answer=[3, [[0, 1, 4], [1, 4, 6], [4, 5, 12]]],
        )
        game = Remix("fusion", DAY, puzzle)
        finish(game)
        self.assertEqual(game.board[5], 12)
        self.assertEqual(game.outcome, "won")
        game = open_game(DAY, "patches")
        game.box(3)
        game.box(6)
        self.assertFalse(game.pieces)
        finish(game)
        self.assertEqual(game.outcome, "won")

    def test_pinpoint_reveals_one_clue_and_accepts_shared_word(self):
        game = Remix(
            "link", DAY, self.data["link"] | {"answer": "Words that come after “open”"}
        )
        self.assertNotIn("Trout", str(game.prompt()))
        game.guess("water")
        self.assertIn("Trout", str(game.prompt()))
        self.assertNotIn("Carp", str(game.prompt()))
        game.guess("open")
        self.assertEqual(game.outcome, "won")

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

    def test_reference_checks_are_date_bound_and_persist_across_rollover(self):
        day = archive.today()
        stamp = day.isoformat()
        url = unscramble.reference_url(stamp, "link")
        num = (day - archive.FIRST["link"]).days + 1
        page = (
            f"<title>LinkedIn Pinpoint Answer Today — No. {num}, Tuesday, December 8, 2026</title>"
            f'<link rel="canonical" href="{url}">'
            '<div class="ah-answer">River fish</div>'
        )
        index = (
            '<a href="/linkedin/pinpoint-answer/2026-12-08/">'
            '<a href="/linkedin/zip-answer/2026-12-09/">'
            '<a href="/linkedin/wend-answer/2025-01-01/">'
        )
        self.assertEqual(list(unscramble.listings(index, day)), [(stamp, "link")])
        self.assertFalse(
            unscramble.matches(
                "link", day, "River fish", page.replace("December 8", "December 7")
            )
        )
        self.assertFalse(
            unscramble.matches(
                "link", day, "River fish", page.replace(url, url + "other")
            )
        )
        self.assertFalse(unscramble.matches("link", day, "Other", page))
        with (
            patch("boredom.unscramble.download", side_effect=[index, page]),
            patch("boredom.unscramble.time.sleep"),
        ):
            self.assertEqual(unscramble.refresh(self.db, day), 8)
        self.assertEqual(archive.confirmed(stamp), ["link"])
        self.assertEqual(archive.calendar_days()[stamp], ["link"])
        self.assertIsNone(archive.lookup(stamp, "binary"))
        daily = open_game(stamp, "link")
        with patch("boredom.archive.today", return_value=date(2026, 12, 9)):
            self.assertEqual(vars(daily), vars(open_game(stamp, "link")))
        with self.db:
            self.db.execute(
                "UPDATE answers SET value=? WHERE day=? AND kind='link'",
                ('"Different"', stamp),
            )
        self.assertIsNone(archive.lookup(stamp, "link"))
        self.assertNotIn(stamp, archive.calendar_days())

    def test_missing_row_retries_only_that_game(self):
        with self.db:
            self.db.execute("DELETE FROM answers WHERE kind='link' AND day=?", (DAY,))
        self.assertNotIn("link", archive.calendar_days()[DAY])
        with (
            patch(
                "boredom.collect.fetch",
                return_value=self.data["link"] | {"answer": "Test"},
            ) as fetch,
            patch("boredom.collect.time.sleep"),
        ):
            collect.update(self.db, archive.today(), 2)
            fetch.assert_called_once_with("link", date.fromisoformat(DAY))
        self.assertEqual(archive.lookup(DAY, "link")["answer"], "Test")

    def test_all_clients_can_use_the_same_solution(self):
        for kind, value in self.data.items():
            with self.subTest(kind=kind):
                game = open_game(DAY, kind)
                self.assertEqual(vars(game), vars(Remix(kind, DAY, value)))
                if kind == "link":
                    submit(game, value["answer"].lower())
                elif kind == "ladder":
                    for i in (1, 0, 2):
                        submit(game, value["rungs"][i][0])
                else:
                    finish(game)
                self.assertEqual(game.outcome, "won")

    def test_supplied_boards_survive_pacific_rollover(self):
        day = "2026-12-15"
        for current in (date(2026, 12, 15), date(2026, 12, 16)):
            with patch("boredom.archive.today", return_value=current):
                self.assertEqual(
                    set(archive.calendar_days()[day]), {"binary", "trails", "ladder"}
                )
                self.assertIsNone(archive.lookup(day, "crowns"))
                tango = open_game(day, "binary")
                self.assertEqual(tango.links, {(8, 9): False})
                self.assertEqual(len(tango.fixed), 10)
                self.assertEqual(
                    list(binary_search(tango.board, tango.links)),
                    [tuple(tango.solution)],
                )
                wend = open_game(day, "trails")
                self.assertEqual("".join(wend.board), "B·E·HLAZRCTO·ETCRMBAH·E·M")
                wend.trace(1)
                self.assertFalse(wend.path)
                for game in (tango, wend):
                    finish(game)
                    self.assertEqual(game.outcome, "won")
                g = open_game(day, "ladder")
                self.assertIn("coffee", g.ladder_clue())
                self.assertEqual(sum("Locked" in line for line in g.prompt()), 2)
                submit(g, "SLIM")
                self.assertFalse(g.solved)
                for _ in range(5):
                    submit(g, g.rungs[g.row_id(g.pos)][0])
                self.assertEqual(g.stage, "sort")
                for cmd in ("2 5", "4 6", "5 6"):
                    submit(g, cmd)
                self.assertEqual(g.stage, "ends")
                for _ in range(2):
                    submit(g, g.rungs[g.row_id(g.pos)][0])
                self.assertEqual(g.outcome, "won")

    def test_hidden_category_and_limited_guesses(self):
        g = open_game(DAY, "link")
        self.assertNotIn("RIVER", g.prompt()[0])
        submit(g, "i")
        submit(g, "i")
        self.assertEqual(g.guesses, ["I"])
        self.assertIn("Trout", g.prompt()[1])
        for letter in "abcd":
            submit(g, letter)
        self.assertEqual(g.outcome, "lost")
        self.assertEqual(g.prompt()[-1], "RIVER FISH")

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
        g = Remix("binary", DAY, dict(size=8, answer=data, cells=[0] * 64, links=[]))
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
        self.assertIn("Archive", render(app, (52, 22)))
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
            patch(
                "boredom.collect.fetch", side_effect=lambda kind, day: self.data[kind]
            ) as fetch,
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
            ["110", "111", "101"],
        )
        self.assertEqual(
            collect.parse(
                "link",
                day,
                "LinkedIn Pinpoint 1 answer, 1 May 2024 : Hidden phrase\U000e0067 . Clues: omitted",
            ),
            "Hidden phrase",
        )
