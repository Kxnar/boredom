"""Run with python3 -m unittest."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from boredom import puzzles as p
from boredom import settings as prefs
from boredom.__main__ import decode
from boredom.app import App
from boredom.games import GAMES, Game, category_match
from boredom.screen import PALETTES, SYMBOLS
from verify_binary import matches


def setUpModule():
    directory = tempfile.TemporaryDirectory()
    unittest.addModuleCleanup(directory.cleanup)
    for name in ("boredom.app.CONFIG", "boredom.settings.PATH"):
        patcher = patch(name, Path(directory.name) / name)
        patcher.start()
        unittest.addModuleCleanup(patcher.stop)


def submit(g, word):
    for ch in word:
        g.key(ch)
    g.key("enter")


def finish(g):
    if g.kind in ("sudoku", "binary"):
        for i, v in enumerate(g.solution):
            if i not in g.fixed:
                g.pos = i
                g.key(str(v))
    elif g.kind == "crowns":
        for i in g.solution:
            g.cell(i, True)
    elif g.kind == "patches":
        for box in g.solution:
            g.cell(min(box))
            g.cell(max(box))
    elif g.kind == "circuit":
        for i in g.solution[1:]:
            g.key({1: "right", -1: "left", g.n: "down", -g.n: "up"}[i - g.pos])
    elif g.kind == "trails":
        for path in g.solution:
            for i in path:
                g.cell(i)
    elif g.kind == "fusion":
        for a, b in g.solution:
            g.cell(a)
            g.cell(b)
    elif g.kind == "ladder":
        for _ in g.middle:
            submit(g, g.rungs[g.row_id(g.pos)][0])
        for i in g.middle:
            if g.stage == "sort" and g.order[i - 1] != i:
                g.select_row(i)
                g.select_row(g.order.index(i) + 1)
        for _ in range(2):
            submit(g, g.rungs[g.row_id(g.pos)][0])
    elif g.kind == "link":
        submit(g, g.names[0])
    elif g.kind == "five":
        submit(g, g.answer)


class TestBoredom(unittest.TestCase):
    def test_all_solutions(self):
        for idx in range(36):
            for kind in GAMES:
                with self.subTest(seed=idx, kind=kind):
                    g = Game(kind, str(idx))
                    finish(g)
                    self.assertTrue(g.done, g.note)
                    self.assertFalse(g.done.startswith("Answer"))

    def test_unique(self):
        for seed in range(10):
            g = Game("binary", seed)
            self.assertEqual(list(p.binary_search(g.board, g.links)), [g.solution])
            g = Game("sudoku", seed)
            self.assertEqual(list(p.sudokus(g.board)), [g.solution])
            g = Game("crowns", seed)
            self.assertEqual(
                [s for s in p.rosters(7) if len({g.regions[i] for i in s}) == 7],
                [g.solution],
            )

    def test_render(self):
        a = App("abc")
        for k in prefs.PUBLIC:
            a.open(k)
            for w, h in [(52, 22), (80, 24), (151, 42)]:
                s = a.draw(w, h)
                if not a.game.typing:
                    self.assertTrue(set(range(a.game.n**2)) <= set(s.hits.values()))
                else:
                    self.assertTrue(
                        set("abcdefghijklmnopqrstuvwxyz") <= set(s.hits.values())
                    )
                self.assertIn("esc", s.hits.values())
                self.assertEqual(s.rows, App("ABC", k).draw(w, h).rows)
                s.ansi()
            finish(a.game)
            a.draw(80, 24).ansi()
            a.key("esc")

    def test_words(self):
        self.assertEqual(len(p.ANSWERS), 2300)
        sizes = [(4, 2347, 4030), (5, 2315, 12972), (6, 4561, 15787)]
        for length, count, legal in sizes:
            answers = p.wordle_answers(length)
            guesses = p.dictionary(length)
            self.assertEqual(len(answers), count)
            self.assertEqual(len(set(answers)), count)
            self.assertEqual(len(guesses), legal)
            self.assertTrue(set(answers) <= guesses)
            self.assertTrue(all(len(word) == length for word in guesses))
        self.assertIn("DETOX", p.wordle_answers(5))
        self.assertIn("SALET", p.dictionary(5))
        self.assertEqual(p.feedback("APPLE", "ALLEY"), [2, 1, 0, 1, 0])
        self.assertEqual(p.feedback("CIVIC", "CIGAR"), [2, 2, 0, 0, 0])
        self.assertEqual(p.feedback("SHEEP", "PEEPS"), [1, 1, 2, 0, 1])
        g = Game("five", "sample")
        submit(g, "zzzzz")
        self.assertEqual(g.guesses, [])
        g.answer = "APPLE"
        for _ in range(6):
            g.key("backspace")
        for _ in range(6):
            submit(g, "slant")
        self.assertEqual(g.done, "Answer · APPLE")

    def test_mouse_and_undo(self):
        a = App("tea", "fusion")
        g = a.game
        before = g.board[:]
        src, dst = g.solution[0]
        a.mouse(src, 0, False)
        a.mouse(dst, 32, False)
        a.mouse(dst, 0, True)
        self.assertNotEqual(g.board, before)
        a.key("u")
        self.assertEqual(g.board, before)
        a.key("esc")
        a.mouse(("open", "five"), 0, False)
        for k in [*"slant", "enter"]:
            a.mouse(k, 0, False)
        self.assertEqual(a.game.guesses, ["SLANT"])
        a.key("esc")
        for key in "089":
            a.key(key)
            self.assertIsNone(a.game)
        a.key("7")
        self.assertEqual(a.game.guesses, ["SLANT"])

    def test_seed_and_settings(self):
        with (
            tempfile.TemporaryDirectory() as td,
            patch("boredom.app.CONFIG", Path(td) / "theme.json"),
        ):
            a = App("first", "binary")
            a.key("theme")
            a.key(("theme", 1))
            a.key(("theme", 6))
            a.key("esc")
            b = App("first", "binary")
            self.assertEqual((b.theme, b.symbol), ("Caelus", "Tiles"))
            a.key("#")
            for ch in "PaRk-7":
                a.key(ch)
            a.key("enter")
            self.assertEqual(a.command, "boredom binary --seed park-7")
            self.assertEqual(App("park-7", "binary").game.solution, a.game.solution)

    def test_input(self):
        b = bytearray(b"\x1b[A\x1b[<0;13")
        self.assertEqual(list(decode(b)), ["up"])
        b.extend(b";8M\x1b[<0;13;8m\x1b")
        self.assertEqual(list(decode(b)), [(12, 7, 0, False), (12, 7, 0, True)])
        self.assertEqual(list(decode(b, True)), ["esc"])


class TestPlay(unittest.TestCase):
    def test_reference_feedback(self):
        g = Game("five", "tea-1204")
        submit(g, "slant")
        submit(g, "price")
        self.assertEqual(p.feedback(g.answer, g.guesses[0]), [0, 0, 0, 0, 1])
        self.assertEqual(p.feedback(g.answer, g.guesses[1]), [0, 0, 0, 2, 0])
        self.assertEqual(g.reward, 100)

    def test_blocked_moves(self):
        g = Game("circuit", "west")
        start = g.pos
        target = g.solution[1]
        g.walls.add(p.edge(start, target))
        g.cell(target)
        self.assertEqual(g.path, [start])
        self.assertEqual(g.pos, start)
        g = Game("sudoku", "west")
        idx = min(g.fixed)
        before = g.board[:]
        g.cell(idx)
        self.assertEqual(g.board, before)
        g = Game("patches", "west")
        g.cell(0)
        g.cell(35)
        self.assertEqual(g.pieces, [])
        self.assertIn("one clue", g.note)

    def test_patches_single_click(self):
        app = App("weekend", "patches")
        g = app.game
        i = next(i for i, (area, _) in g.labels.items() if area == 1)
        app.mouse(i, 0, False)
        app.mouse(i, 0, True)
        self.assertEqual(g.pieces, [{i}])
        self.assertIsNone(g.pick)
        app.mouse(i, 0, False)
        app.mouse(i, 0, True)
        self.assertEqual(g.pieces, [])
        g.undo()
        self.assertEqual(g.pieces, [{i}])
        j = next(j for j, (area, _) in g.labels.items() if area > 1)
        app.mouse(j, 0, False)
        app.mouse(j, 0, True)
        self.assertEqual(g.pick, j)

    def test_all_mouse_targets(self):
        for k in prefs.PUBLIC:
            a = App("weekend", k)
            s = a.draw(80, 24)
            if not a.game.typing:
                for i in range(a.game.n**2):
                    self.assertGreaterEqual(list(s.hits.values()).count(i), 3)
            for modal in ("theme", "seed", "?", "reset"):
                a.show(modal)
                s = a.draw(52, 22)
                self.assertIn("esc", s.hits.values())
                a.key("esc")
            self.assertIsNone(a.modal)


class TestBinairo(unittest.TestCase):
    def test_reference_unique(self):
        g = Game("binary", "e002e7a4")
        self.assertEqual(matches(g).bit_count(), 1)
        g.board = [0] * 36
        g.links = {}
        self.assertEqual(matches(g).bit_count(), 11222)

    def test_style_and_theme_persistence(self):
        with (
            tempfile.TemporaryDirectory() as td,
            patch("boredom.app.CONFIG", Path(td) / "theme.json") as cfg,
        ):
            cfg.write_text('["Caelus","Sky"]')
            a = App("e002e7a4", "binary")
            self.assertEqual(a.style, "Pixel art")
            a.key("1")
            board = a.game.board[:]
            a.key("p")
            self.assertEqual(App("again").style, "Text")
            a.key("t")
            screen = a.draw(52, 22)
            for name in ("Text", "Pixel art"):
                y = next(
                    i
                    for i, row in enumerate(screen.rows)
                    if name in "".join(c[0] for c in row)
                )
                a.mouse(screen.hits[screen.cx - 10, y], 0, False)
                self.assertEqual(App("again").style, name)
            a.key("esc")
            self.assertEqual(
                (a.theme, a.symbol, a.style), ("Caelus", "Sky", "Pixel art")
            )
            self.assertEqual(a.game.board, board)

    def test_centering(self):
        a = App("e002e7a4", "binary")
        for w, h in [(52, 22), (80, 24), (59, 30), (172, 39), (130, 50)]:
            a.style = "Text"
            a.symbol = "Sky"
            s = a.draw(w, h)
            coords = {}
            for (x, y), i in s.hits.items():
                if isinstance(i, int):
                    coords.setdefault(i, []).append((x, y))
            centers = {
                i: tuple((min(axis) + max(axis)) // 2 for axis in zip(*cells))
                for i, cells in coords.items()
            }
            for (i, j), equal in a.game.links.items():
                x, y = ((a + b) // 2 for a, b in zip(centers[i], centers[j]))
                self.assertEqual(s.rows[y][x][0], "=" if equal else "×")
            for i in a.game.fixed:
                x, y = centers[i]
                self.assertEqual(s.rows[y][x][0], s.glyphs[a.game.board[i] - 1])
            if h == 39:
                self.assertEqual(len(coords[0]), 9 * 3)
            for theme in PALETTES:
                a.theme = theme
                for symbol in SYMBOLS:
                    a.symbol = symbol
                    a.style = "Pixel art"
                    rendered = a.draw(w, h)
                    self.assertEqual(rendered.hits, s.hits)
                    rendered.ansi()
                    if symbol == "Sky":
                        idx = min(a.game.fixed)
                        x, y = centers[idx]
                        self.assertEqual(
                            rendered.rows[y][x][0],
                            "▀" if h >= 30 else rendered.glyphs[a.game.board[idx] - 1],
                        )


class FootTests(unittest.TestCase):
    def test_detection(self):
        import os
        import struct

        from boredom import foot

        if os.name != "posix":
            self.skipTest("Foot detection requires a POSIX terminal")

        with (
            patch.dict(os.environ, {"TERM": "foot"}, clear=True),
            patch.object(foot, "cairo", True),
            patch("fcntl.ioctl", return_value=struct.pack("HHHH", 46, 189, 1890, 1012)),
        ):
            self.assertEqual(foot.terminal_size(0), (189, 46, (10, 22)))
            os.environ["TMUX"] = "mock"
            self.assertEqual(foot.terminal_size(0), (189, 46, None))

    def test_foot_boards(self):
        from boredom import foot

        if not foot.cairo:
            self.skipTest("Pycairo unavailable")
        for kind in (
            "binary",
            "crowns",
            "circuit",
            "sudoku",
            "patches",
            "fusion",
        ):
            a = App("50a78e4c", kind)
            a.style = "Text"
            a.symbol = "Sky"
            w, h = 189, 46
            normal = a.draw(w, h)
            scaled = a.draw(w, h, (10, 22))
            self.assertEqual(normal.hits, scaled.hits)
            self.assertTrue(scaled.graphics)
            self.assertIn("\033P0;1;0q", scaled.ansi())
            self.assertNotIn("\033P", scaled.ansi(scaled))
            a.key("?")
            help_screen = a.draw(w, h, (10, 22))
            self.assertNotIn("\033P", help_screen.ansi(scaled))
            self.assertIn("\033P", scaled.ansi(help_screen))
            a.key("esc")
            # The four-row Fusion board still fits multi-line tiles at 80x24.
            self.assertEqual(bool(a.draw(80, 24, (10, 22)).graphics), kind == "fusion")
            finish(a.game)
            self.assertTrue(a.game.done)
            a.draw(w, h, (10, 22)).ansi(scaled)


class PreferencesTests(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        mock = patch.object(prefs, "PATH", Path(td.name) / "prefs.json")
        mock.start()
        self.addCleanup(mock.stop)

    def test_matrix(self):
        for kind in prefs.PUBLIC:
            for size in prefs.SIZES[kind]:
                for level in prefs.LEVELS:
                    with self.subTest(kind=kind, size=size, difficulty=level):
                        a = App("matrix", kind, size=size, level=level)
                        g = a.game
                        self.assertEqual(g.n, size)
                        self.assertEqual(g.hard, level == "Hard")
                        if kind == "binary":
                            self.assertEqual(
                                list(p.binary_search(g.board, g.links)), [g.solution]
                            )
                        if kind == "sudoku":
                            self.assertEqual(list(p.sudokus(g.board)), [g.solution])
                        if kind == "crowns":
                            self.assertEqual(
                                [
                                    s
                                    for s in p.rosters(size)
                                    if len({g.regions[i] for i in s}) == size
                                ],
                                [g.solution],
                            )
                        if kind == "patches" and g.hard:
                            self.assertEqual(
                                len(
                                    list(
                                        p.patch_solutions(
                                            p.patch_choices(g.labels, size)
                                        )
                                    )
                                ),
                                1,
                            )
                        for w, h in [(52, 22), (80, 24), (189, 46)]:
                            screen = a.draw(w, h)
                            screen.ansi()
                            if not g.typing:
                                self.assertEqual(
                                    {i for i in screen.hits.values() if type(i) is int},
                                    set(range(size**2)),
                                )
                        finish(g)
                        self.assertTrue(g.done, g.note)
                        a.draw(80, 24).ansi()

    def test_controls(self):
        a = App("try", "binary")
        a.key("`")
        self.assertEqual(a.modal, "settings")
        a.key("right")
        a.key("down")
        a.key("left")
        a.key("`")
        self.assertEqual((a.game.hard, a.game.n), (True, 4))
        b = App("new", "binary")
        self.assertEqual((b.game.hard, b.game.n), (True, 4))
        self.assertEqual(App("new", "binary", shared=True).game.n, 6)
        self.assertEqual(App(a.code, "binary", shared=True).game.board, a.game.board)
        a.key("1")
        a.key("`")
        a.key("x")
        a.key("q")
        self.assertEqual(a.modal, "apply")
        a.key("esc")
        a.key("d")
        self.assertTrue(a.game.hard)
        a.key("esc")
        a.key("esc")
        self.assertTrue(a.running)
        a.key("n")
        a.key("q")
        a.key("y")
        self.assertFalse(a.running)

    def test_sudoku_check(self):
        a = App("matrix", "sudoku")
        g = a.game
        i = g.pos
        g.key("m")
        g.key("3")
        self.assertEqual(g.pencil[i], {3})
        g.key("m")
        v = next(g.board[j] for j in p.sudoku_peers(6)[i] if g.board[j])
        g.key(str(v))
        self.assertTrue(g.errors())
        self.assertFalse(g.errors(visible=True))
        g.key("c")
        self.assertTrue(g.errors(visible=True))

    def test_word_shortcuts_and_caps_warning(self):
        a = App("tea-67", "five", shared=True)
        for ch in "pique":
            a.key(ch)
        self.assertEqual(a.game.entry, "PIQUE")
        a.key("enter")
        self.assertEqual(a.game.guesses, ["PIQUE"])
        for ch in "price":
            a.key(ch)
        self.assertEqual(a.game.entry, "PRICE")
        for caps in (True, False):
            a.caps_lock = caps
            footer = "".join(cell[0] for cell in a.draw(52, 22).rows[-1])
            self.assertEqual("CAPS LOCK IS ON" in footer, caps)
        self.assertTrue(next(decode(bytearray(b"\x1b[105;65;73u"))).caps_lock)

    def test_five_q_and_hard(self):
        a = App("tea-67", "five", level="Hard")
        a.key("q")
        self.assertEqual(a.game.entry, "Q")
        a.key("backspace")
        submit(a.game, "SLANT")
        submit(a.game, "PRICE")
        self.assertEqual(a.game.guesses, ["SLANT"])
        self.assertTrue(category_match("coffees", ["COFFEE", "COFFEE DRINKS"]))
        self.assertFalse(category_match("tea", ["COFFEE"]))
        self.assertTrue({"link", "trails", "ladder"}.isdisjoint(prefs.PUBLIC))

    def test_tokens(self):
        self.assertEqual(App("old.400003001").code, "old.4000031")
        for kind in prefs.PUBLIC:
            for profile in prefs.profiles(kind):
                conf = prefs.preferences()
                conf[kind].update(profile)
                _, decoded = prefs.load_token(
                    prefs.token("id", conf), prefs.preferences()
                )
                self.assertEqual(conf, decoded)


class StandardBinairoTests(unittest.TestCase):
    def test_identical_rows_and_columns(self):
        g = Game("binary", "repeat", {"size": 4})
        board = [1, 2, 1, 2, 2, 1, 2, 1] * 2
        g.board = board[:]
        g.links = {}
        g.fixed = set()
        self.assertEqual(g.errors(), set())
        self.assertEqual(list(p.binary_search(board, {})), [tuple(board)])
        g.validate()
        self.assertTrue(g.done)
        # The bottom-left corner has both values available without
        # duplicate rejection. Never report this square as forced.
        partial = [1, 2, 1, 2, 2, 1, 2, 1, 0, 0, 0, 0, 0, 0, 0, 0]
        self.assertEqual({s[12] for s in p.binary_search(partial, {})}, {1, 2})
        self.assertNotIn(12, next(p.binary_deductions(partial, {}), {}))

    def test_each_step_forced(self):
        for n in prefs.SIZES["binary"]:
            for level in prefs.LEVELS:
                a = App("deduce", "binary", size=n, level=level)
                g = a.game
                while not g.done:
                    a.key("i")
                    self.assertIn("?", g.note)
                    move = p.binary_hint(g.board, g.links)
                    idx = move[0]
                    self.assertFalse(g.board[idx])
                    g.pos = idx
                    opposite = g.board[:]
                    opposite[idx] = 3 - move[1]
                    self.assertIsNone(next(p.binary_search(opposite, g.links), None))
                    g.key(str(move[1]))
                self.assertEqual(tuple(g.board), g.solution)

    def test_order_and_controls(self):
        for kind in prefs.PUBLIC:
            for key, _, choices in prefs.fields(kind):
                if key in ("size", "attempts"):
                    self.assertEqual(tuple(sorted(choices)), choices)
            a = App("keys", kind, shared=True)
            self.assertEqual(a.game.n, prefs.SEED_SIZES[kind][0])
            self.assertIn("style", a.draw(100, 35).hits.values())
            before = a.style
            a.key("P" if a.game.typing else "p")
            self.assertNotEqual(a.style, before)
            if a.game.typing:
                a.mouse("p", 0, False)
                a.mouse("q", 0, False)
                self.assertEqual(a.game.entry, "PQ")
            a.key("`")
            self.assertEqual(a.modal, "settings")
            a.key("`")
            self.assertIsNone(a.modal)
            a.key("esc")
            self.assertIsNone(a.game)
            a.open(kind)
            a.key("Q" if a.game.typing else "q")
            self.assertIsNone(a.game)
        self.assertEqual(App("foo.400000000").config["binary"]["size"], 6)


class HeldKeysTests(unittest.TestCase):
    def test_circuit_hold_undo(self):
        for key in (b"117;1", b"122;5"):  # u and Ctrl-Z
            a = App("test", "circuit")
            g = a.game
            for cell in g.solution[1:5]:
                g.cell(cell)
            events = bytearray(b"".join(b"\x1b[" + key + b":" + phase + b"u"
                                        for phase in (b"1", b"2", b"2", b"3")))
            for event in decode(events):
                a.keyboard(event.key, event.phase)
            self.assertEqual(g.path, list(g.solution[:2]))
            self.assertEqual(g.pos, g.path[-1])
            a.key("#")
            self.assertFalse(a.keyboard("u", 2))
            self.assertEqual(len(g.history), 1)

    def test_foot_events(self):
        from boredom.__main__ import KeyEvent

        buf = bytearray(b"\x1b[32;1:1;32u\x1b[32;1:2;32u\x1b[1;1:")
        events = list(decode(buf))
        buf.extend(b"1C\x1b[1;1:2C\x1b[32;1:3u\x1b[1;1:2C\x1b[1;1:3C")
        events.extend(decode(buf))
        self.assertEqual(events[0], KeyEvent(" ", 1))
        a = App("test", "crowns")
        for event in events:
            a.keyboard(event.key, event.phase)
        self.assertEqual(a.game.board[:4], [1, 1, 1, 0])
        self.assertEqual(a.game.pos, 3)
        a.key("u")
        self.assertFalse(any(a.game.board))
        self.assertEqual(a.game.pos, 0)
        self.assertEqual(
            list(decode(bytearray(b"\x1b[99;5:1u\x1b[112;2:1;80u\x1b[27;1:1u\x1b[O"))),
            [
                KeyEvent("quit", 1),
                KeyEvent("P", 1),
                KeyEvent("esc", 1),
                KeyEvent("blur", 3),
            ],
        )

    def test_digits_and_cancellation(self):
        for game in ("crowns", "binary", "sudoku"):
            a = App("test", game)
            g = a.game
            g.fixed = {2}
            g.pos = 0
            g.board[:5] = [0, 0, 2, 0, 0]
            a.keyboard("1", 1)
            a.keyboard("l", 1)
            a.keyboard("l", 2)
            a.keyboard("l", 2)
            a.keyboard("blur", 3)
            a.keyboard("l", 2)
            self.assertEqual(g.board[:5], [1, 1, 2, 1, 0])
            a.keyboard("0", 1)
            a.keyboard("h", 1)
            a.key("`")
            a.key("`")
            a.keyboard("h", 1)
            a.keyboard("h", 2)
            self.assertEqual(g.board[:5], [1, 1, 2, 0, 0])

    def test_pencil_and_existing_marks(self):
        a = App("test", "sudoku")
        g = a.game
        g.options["notes"] = True
        g.fixed = set()
        g.pos = 0
        g.board[:4] = [0, 0, 5, 0]
        for key in ("3", "l", "l", "l", "h", "h"):
            a.keyboard(key, 1)
            if key != "3":
                a.keyboard(key, 3)
        a.keyboard("3", 3)
        self.assertEqual(g.pencil, {0: {3}, 1: {3}, 3: {3}})
        a.key("u")
        self.assertFalse(g.pencil)
        self.assertEqual(g.board[2], 5)
        g.options.update(empty=True, notes=False)
        for key in ("4", "l", "l", "l"):
            a.keyboard(key, 1)
        self.assertEqual(g.board[:4], [4, 4, 5, 4])

    def test_legacy(self):
        a = App("test", "crowns")
        a.key("1")
        a.key("right")
        self.assertEqual(a.game.board[:2], [1, 0])


class HintTests(unittest.TestCase):
    def test_every_game(self):
        for kind in prefs.PUBLIC:
            with self.subTest(kind=kind):
                a = App("hint", kind, shared=True)
                g = a.game
                before = (
                    g.pos,
                    g.board[:],
                    g.path[:],
                    g.guesses[:],
                    g.entry,
                    len(g.history),
                    g.pick,
                )
                for size in ((52, 22), (80, 24), (189, 46)):
                    self.assertIn("hint", a.draw(*size).hits.values())
                a.key("I" if g.typing else "i")
                self.assertTrue(g.note)
                expected = g.note
                g.note = ""
                a.mouse("hint", 0, False)
                self.assertEqual(g.note, expected)
                a.key("?")
                self.assertIn("hint", a.draw(80, 24).hits.values())
                a.key("i")
                self.assertIsNone(a.modal)
                self.assertEqual(g.note, expected)
                self.assertEqual(
                    before,
                    (
                        g.pos,
                        g.board,
                        g.path,
                        g.guesses,
                        g.entry,
                        len(g.history),
                        g.pick,
                    ),
                )
                if g.typing:
                    a.mouse("i", 0, False)
                    a.key("i")
                    self.assertEqual(g.entry, "II")

    def test_screenshot_pair(self):
        a = App("c4886071.400000000", "crowns")
        g = a.game
        for i in (0, 9, 10, 14, 15, 18, 19, 20, 23, 24, 35, 37, 38, 42, 43, 46, 47, 48):
            g.board[i] = 1
        g.pos = 6
        a.key("i")
        self.assertEqual(
            g.note,
            "Rows 3 and 7 must split columns C and D.\nWhat can you rule out in rows 1 and 5?",
        )
        self.assertEqual(g.pos, 6)
        first = g.note
        a.key("left")
        self.assertEqual(g.note, first)
        self.assertEqual(g.pos, 5)
        for i in (2, 3, 30, 31):
            g.board[i] = 1
        a.key("i")
        self.assertNotEqual(g.note, first)
        self.assertNotIn("G1", g.note)

    def test_hints_ask_instead_of_playing(self):
        for kind in prefs.PUBLIC:
            for level in prefs.LEVELS:
                with self.subTest(kind=kind, level=level):
                    a = App("next", kind, level=level, shared=True)
                    g = a.game
                    pos = g.pos
                    a.key("I" if g.typing else "i")
                    self.assertEqual(g.pos, pos)
                    self.assertTrue(g.note.endswith("?"), g.note)
                    self.assertNotRegex(
                        g.note,
                        r"Crown at|[A-J]\d+ = |letter \d+ is|merge [A-Z]\d|move (up|down|left|right)|swap middle rows|only solution",
                    )
                    for width, height in ((52, 22), (189, 46)):
                        rendered = [
                            "".join(c[0] for c in row).strip()
                            for row in a.draw(width, height).rows
                        ]
                        for line in g.note.splitlines():
                            self.assertIn(line, rendered)
                    finish(g)
                    self.assertTrue(g.done, g.note)

    def test_word_hints_use_visible_evidence(self):
        a = App("tea-67", "five", shared=True)
        g = a.game
        g.guesses = ["SLANT"]
        g.answer = "PRICE"
        a.key("I")
        prompt = g.note
        g.answer = "CHORD"
        a.key("I")
        self.assertEqual(g.note, prompt)
        g.answer = "STALE"
        a.key("I")
        self.assertNotEqual(g.note, prompt)
        self.assertNotIn(g.answer, g.note)

    def test_blocked_states(self):
        a = App("next", "crowns")
        g = a.game
        g.pos = g.solution[0]
        a.key("1")
        a.key("i")
        self.assertIn("Check", g.note)
        a = App("next", "sudoku")
        g = a.game
        a.key(str(g.solution[g.pos] % g.n + 1))
        a.key("i")
        self.assertIn("Check", g.note)
        a = App("next", "fusion")
        a.game.board = [2] + [0] * 14 + [2]
        a.key("i")
        self.assertIn("undo", a.game.note.lower())
        a = App("next", "circuit", size=4)
        g = a.game
        g.path = [0, 1]
        g.labels = {0: 1, 12: 2}
        g.solution = [0, 4, 8, 12]
        g.walls = set()
        a.key("i")
        self.assertIn("?", g.note)
        g.walls = {(1, 2), (1, 5)}
        a.key("i")
        self.assertIn("undo", g.note)
