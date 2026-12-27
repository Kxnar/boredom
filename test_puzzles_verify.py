"""Property-based and independent solver verification tests for boredom."""

from __future__ import annotations

import copy
import random
import string
import unittest

from boredom import hints
from boredom import puzzles as p
from boredom import settings as prefs
from boredom.games import Game, category_match
import verify_puzzles as vp


class IndependentSolverTests(unittest.TestCase):
    """Independent reference solver validation across all 10 games, sizes, and levels."""

    def test_all_games_sizes_and_difficulties(self):
        # Fast CI budget: cover every (game, size, difficulty) combination.
        slow_single = {
            ("binary", 10, "Hard"),
            ("sudoku", 9, "Hard"),
            ("crowns", 8, "Hard"),
            ("patches", 8, "Hard"),
            ("fusion", 5, "Hard"),
        }
        for kind in vp.ALL_GAMES:
            for size in prefs.SIZES[kind]:
                for level in prefs.LEVELS:
                    hard = level == "Hard"
                    n_seeds = 1 if (kind, size, level) in slow_single else 2
                    for idx in range(n_seeds):
                        seed = f"ci-{kind}-{size}-{level}-{idx}"
                        with self.subTest(
                            game=kind, size=size, difficulty=level, seed=seed
                        ):
                            res = vp.verify_game(kind, seed, size, hard)
                            self.assertTrue(res["valid"], res["error"])
                            if kind in ("binary", "sudoku", "crowns", "ladder") or (
                                kind == "patches" and hard
                            ):
                                self.assertTrue(
                                    res["unique"],
                                    f"expected unique solution for {kind} {size} {level} ({seed})",
                                )

    def test_crowns_regions_always_4_connected(self):
        for size in prefs.SIZES["crowns"]:
            for idx in range(3):
                g = Game("crowns", f"conn-{size}-{idx}", {"size": size})
                ok, err = vp.check_regions_connected(g.regions, size)
                self.assertTrue(ok, err)
        # Disconnected region must be rejected by independent BFS check
        disconnected = [
            0, 1, 2, 3, 4,
            1, 1, 2, 3, 4,
            2, 2, 2, 3, 4,
            3, 3, 3, 3, 4,
            4, 4, 4, 4, 0,  # cell 24 is region 0, disconnected from cell 0
        ]
        ok, _ = vp.check_regions_connected(disconnected, 5)
        self.assertFalse(ok)

    def test_ladder_middle_induced_path_uniqueness(self):
        for size in prefs.SIZES["ladder"]:
            for level in prefs.LEVELS:
                g = Game("ladder", f"ind-{size}-{level}", {"size": size, "difficulty": level})
                words = [w for w, _ in g.rungs]
                ok, err = vp.check_ladder_induced_path(words[1:-1])
                self.assertTrue(ok, err)
        # A path with a chord (COLD-CORD-CARD-WARD-WARM? COLD-CORD-CARD-CORD no;
        # e.g., CAT-BAT-BAD-CAD has chord CAT-CAD) must fail induced-path check.
        ok, _ = vp.check_ladder_induced_path(["CATS", "BATS", "BADS", "CADS"])
        self.assertFalse(ok)

    def test_solvers_reject_corrupted_instances(self):
        # Binary: break a link
        gb = Game("binary", "corrupt-bin", {"size": 6})
        bad_sol = list(gb.solution)
        bad_sol[0] = 3 - bad_sol[0]
        self.assertFalse(vp.verify_binary_solution(gb.board, gb.links, bad_sol, 6)[0])

        # Sudoku: swap two cells in a row
        gs = Game("sudoku", "corrupt-sud", {"size": 6})
        bad_s = list(gs.solution)
        bad_s[0], bad_s[1] = bad_s[1], bad_s[0]
        self.assertFalse(vp.verify_sudoku_solution(gs.board, bad_s, 6)[0])

        # Crowns: put two crowns adjacent
        gc = Game("crowns", "corrupt-cr", {"size": 5})
        self.assertFalse(vp.verify_crowns_solution(gc.regions, (0, 6, 12, 18, 24), 5)[0])

        # Patches: drop one piece
        gp = Game("patches", "corrupt-pa", {"size": 4})
        self.assertFalse(vp.verify_patches_solution(gp.labels, gp.solution[:-1], 4)[0])

        # Circuit: reverse path (violates checkpoint order) and invalid walls
        gz = Game("circuit", "corrupt-ci", {"size": 4})
        self.assertFalse(
            vp.verify_circuit_solution(list(reversed(gz.solution)), gz.labels, gz.walls, 4)[0]
        )
        self.assertFalse(
            vp.verify_circuit_solution(gz.solution, gz.labels, gz.walls | {(0, 15)}, 4)[0]
        )
        self.assertFalse(
            vp.verify_circuit_solution(gz.solution, gz.labels, gz.walls | {(-1, 0)}, 4)[0]
        )

        # Ladder: corrupted clue text must fail
        gl = Game("ladder", "west", {"size": 7})
        bad_rungs = list(gl.rungs)
        bad_rungs[0] = (bad_rungs[0][0], "wrong clue")
        self.assertFalse(vp.verify_ladder_solution(bad_rungs, gl.order, 7)[0])

        # Fusion: truncated move list leaves >1 tile
        gf = Game("fusion", "corrupt-fu", {"size": 4})
        self.assertFalse(vp.verify_fusion_solution(gf.board, gf.solution[:-1], 4)[0])

    def test_five_seeded_variation_and_pinned_answers(self):
        self.assertEqual(Game("five", "tea-1204").answer, "DUTCH")
        self.assertEqual(Game("five", "west").answer, "TEDDY")
        answers = {Game("five", f"distinct-{i}").answer for i in range(25)}
        self.assertGreaterEqual(len(answers), 20)

    def test_helper_edge_cases_and_missing_word_lists(self):
        import shutil
        import subprocess
        import sys
        import tempfile
        from pathlib import Path

        self.assertEqual(p.turns([]), 0)
        self.assertEqual(p.turns([0]), 0)
        self.assertEqual(p.turns([0, 1]), 0)
        board12, sol12, links12 = p.binary_grid(random.Random(0), 12, False)
        self.assertEqual(len(board12), 144)
        self.assertEqual(len(sol12), 144)
        ok, err = vp.verify_binary_solution(board12, links12, sol12, 12)
        self.assertTrue(ok, err)

        # Missing word list fails cleanly at import time without reading all lists.
        repo = Path(__file__).resolve().parent
        with tempfile.TemporaryDirectory() as td:
            pkg = Path(td) / "boredom"
            shutil.copytree(repo / "boredom", pkg)
            (pkg / "data" / "wordle-5-mystery.txt").unlink()
            res = subprocess.run(
                [sys.executable, "-c", "import boredom.puzzles"],
                cwd=td,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(res.returncode, 0)
            self.assertIn("FileNotFoundError", res.stderr)
            self.assertIn("wordle-5-mystery.txt", res.stderr)

    def test_cli_and_golden_guards(self):
        import tempfile
        from pathlib import Path
        from bench import puzzle_bench as pb

        with self.assertRaises(ValueError):
            vp.run_suite(())
        with self.assertRaises(SystemExit):
            vp.main(["--games", ","])
        with self.assertRaises(ValueError):
            vp.run_suite(("five",), seeds_override=0)
        with self.assertRaises(ValueError):
            vp.run_suite(("five",), seeds_override=1, dates=-1)
        with self.assertRaises(SystemExit) as cm:
            vp.main(["--seeds", "0"])
        self.assertEqual(cm.exception.code, 2)

        with self.assertRaises(ValueError):
            pb.generate_golden(seeds_per_mode=0)
        with self.assertRaises(ValueError):
            pb.run_benchmarks(runs=0)
        with self.assertRaises(ValueError):
            pb.verify_golden({"entries": []})
        with self.assertRaises(ValueError):
            pb.verify_golden({"entries": [{"game": "five", "size": 5, "difficulty": "Easy", "hashes": {"a": "b"}}]})

        with tempfile.TemporaryDirectory() as td:
            same = Path(td) / "golden.json"
            with self.assertRaises(SystemExit) as cm:
                pb.main(["--save-golden", str(same), "--verify-golden", str(same)])
            self.assertEqual(cm.exception.code, 2)
            with self.assertRaises(SystemExit) as cm:
                pb.main(["--save-golden", str(same), "--golden-seeds", "0"])
            self.assertEqual(cm.exception.code, 2)

            same.write_text("keep this baseline")
            alias = same.with_name("alias.json")
            alias.hardlink_to(same)
            with self.assertRaises(SystemExit):
                pb.main(["--verify-golden", str(same), "--json", str(alias)])
            self.assertEqual(same.read_text(), "keep this baseline")

        # Golden state hash distinguishes Five attempt counts.
        h4 = pb.state_sha256(Game("five", "west", {"attempts": 4}))
        h8 = pb.state_sha256(Game("five", "west", {"attempts": 8}))
        self.assertNotEqual(h4, h8)


class FeedbackPropertyTests(unittest.TestCase):
    """2,000+ seeded pairs comparing puzzles.feedback against independent feedback_ref."""

    def test_feedback_2000_seeded_pairs_and_stress_cases(self):
        rng = random.Random(20260401)
        checked = 0

        # 1. Targeted edge cases across lengths 4, 5, 6
        edge_pairs = [
            ("AAAA", "AAAA"),
            ("AAAA", "AAAB"),
            ("AAAB", "AAAA"),
            ("AABB", "BBAA"),
            ("ABAB", "BABA"),
            ("ABCD", "EFGH"),
            ("AAAAA", "AAAAA"),
            ("AAAAA", "BBBBB"),
            ("AABBB", "BBBAA"),
            ("SHEEP", "PEEPS"),
            ("APPLE", "ALLEY"),
            ("CIVIC", "CIGAR"),
            ("SASSY", "ASSES"),
            ("MAMMA", "AMMAN"),
            ("BANANA", "NABANA"),
            ("AAAAAA", "AAABBB"),
            ("ABCDEF", "FEDCBA"),
            ("XXYYZZ", "ZZXXYY"),
        ]
        for ans, guess in edge_pairs:
            self.assertEqual(p.feedback(ans, guess), vp.feedback_ref(ans, guess))
            checked += 1

        # 2. 2,000 seeded random pairs stressing repeated letters, small alphabets,
        # disjoint alphabets, anagrams, and all-same strings across lengths 4, 5, 6.
        for i in range(2000):
            length = (4, 5, 6)[i % 3]
            mode = i % 5
            if mode == 0:
                # Heavy repetition (small alphabet of 2-3 chars)
                alpha = rng.sample(string.ascii_uppercase, rng.choice((2, 3)))
                ans = "".join(rng.choices(alpha, k=length))
                guess = "".join(rng.choices(alpha, k=length))
            elif mode == 1:
                # Exact anagrams with repeated letters
                alpha = rng.sample(string.ascii_uppercase, rng.randint(2, length))
                ans_chars = rng.choices(alpha, k=length)
                guess_chars = ans_chars[:]
                rng.shuffle(guess_chars)
                ans = "".join(ans_chars)
                guess = "".join(guess_chars)
            elif mode == 2:
                # Disjoint alphabets (all zeros)
                pool = rng.sample(string.ascii_uppercase, 10)
                ans = "".join(rng.choices(pool[:5], k=length))
                guess = "".join(rng.choices(pool[5:], k=length))
            elif mode == 3:
                # All-same vs mixed
                ch = rng.choice(string.ascii_uppercase)
                ans = ch * length
                guess = "".join(
                    ch if rng.random() < 0.5 else rng.choice(string.ascii_uppercase)
                    for _ in range(length)
                )
            else:
                # General full alphabet
                ans = "".join(rng.choices(string.ascii_uppercase, k=length))
                guess = "".join(rng.choices(string.ascii_uppercase, k=length))

            got = p.feedback(ans, guess)
            ref = vp.feedback_ref(ans, guess)
            self.assertEqual(got, ref, f"mismatch for answer={ans} guess={guess}")

            # Structural invariants
            self.assertEqual(len(got), length)
            self.assertTrue(all(m in (0, 1, 2) for m in got))
            for ch in set(guess):
                colored = sum(1 for gch, m in zip(guess, got) if gch == ch and m > 0)
                self.assertLessEqual(colored, ans.count(ch))
            if ans == guess:
                self.assertEqual(got, [2] * length)
            if set(ans).isdisjoint(set(guess)):
                self.assertEqual(got, [0] * length)
            checked += 1

        self.assertGreaterEqual(checked, 2000)


class MergeAlgebraPropertyTests(unittest.TestCase):
    """Algebraic invariants for puzzles.merge_result vs independent merge_ref."""

    def test_commutativity_semantics_and_invalid_rejection(self):
        values = [-5, -4, -3, -2, -1, 0, 1, 2, 3, 4, 6, 8, 16, 32, 64, 128, 256]
        for a in values:
            for b in values:
                got = p.merge_result(a, b)
                ref = vp.merge_ref(a, b)
                self.assertEqual(got, ref, f"merge_result({a}, {b}) != merge_ref")
                # Commutativity for all pairs
                self.assertEqual(got, p.merge_result(b, a))
                # Holes always rejected
                if a == 0 or b == 0:
                    self.assertIsNone(got)
                # Operator + operator always rejected
                elif a < 0 and b < 0:
                    self.assertIsNone(got)
                # Equal positive numbers double
                elif a > 0 and b > 0:
                    if a == b:
                        self.assertEqual(got, 2 * a)
                    else:
                        self.assertIsNone(got)

        # Operator semantics explicitly checked across positive range
        for v in (1, 2, 3, 5, 8, 16, 100):
            self.assertEqual(p.merge_result(-1, v), 2 * v)
            self.assertEqual(p.merge_result(v, -1), 2 * v)
            self.assertEqual(p.merge_result(-2, v), 4 * v)
            self.assertEqual(p.merge_result(v, -2), 4 * v)
            self.assertEqual(p.merge_result(-3, v), v + 2)
            self.assertEqual(p.merge_result(v, -3), v + 2)
            self.assertIsNone(p.merge_result(-4, v))


class GeometryPropertyTests(unittest.TestCase):
    """Geometry invariants for puzzles.rectangle and puzzles.shape across sizes 4..10."""

    def test_rectangle_and_shape_invariants(self):
        rng = random.Random(20260402)
        for n in range(4, 11):
            n2 = n * n
            # Exhaustive for n <= 6, sampled 200 pairs for n > 6
            if n <= 6:
                pairs = [(a, b) for a in range(n2) for b in range(n2)]
            else:
                pairs = [(rng.randrange(n2), rng.randrange(n2)) for _ in range(250)]
            for a, b in pairs:
                rect = p.rectangle(a, b, n)
                self.assertEqual(rect, p.rectangle(b, a, n))
                ra, ca = divmod(a, n)
                rb, cb = divmod(b, n)
                r0, r1 = min(ra, rb), max(ra, rb)
                c0, c1 = min(ca, cb), max(ca, cb)
                h = r1 - r0 + 1
                w = c1 - c0 + 1

                # Anti-diagonal corners yield the identical rectangle
                self.assertEqual(rect, p.rectangle(r0 * n + c1, r1 * n + c0, n))
                self.assertIn(a, rect)
                self.assertIn(b, rect)
                self.assertEqual(len(rect), w * h)
                self.assertEqual(min(rect), r0 * n + c0)
                self.assertEqual(max(rect), r1 * n + c1)
                # Verify all cells fall inside bounding box
                for cell in rect:
                    cr, cc = divmod(cell, n)
                    self.assertTrue(r0 <= cr <= r1 and c0 <= cc <= c1)
                # Shape matches aspect ratio
                expected_shape = "=" if w == h else (">" if w > h else "^")
                self.assertEqual(p.shape(rect, n), expected_shape)


class CategoryMatchPropertyTests(unittest.TestCase):
    """Normalization, articles, plurals, punctuation, and false-positive rejection."""

    def test_normalization_articles_plurals_and_punctuation(self):
        # Leading articles & prefixes
        for prefix in ("", "a ", "an ", "the ", "types of ", "kinds of ", "THE  "):
            self.assertTrue(category_match(prefix + "planet", ["PLANETS"]))
            self.assertTrue(category_match(prefix + "planets", ["PLANET"]))
            self.assertTrue(category_match(prefix + "berry", ["BERRIES"]))
            self.assertTrue(category_match(prefix + "berries", ["BERRIES"]))

        # Punctuation and casing normalization
        self.assertTrue(category_match("solar-system!", ["SOLAR SYSTEM"]))
        self.assertTrue(category_match("  coffee---drinks.  ", ["COFFEE DRINKS"]))
        self.assertTrue(category_match("Chess, Pieces?", ["CHESS PIECES"]))

        # Singular / plural (-S and -IES/-Y)
        self.assertTrue(category_match("tree", ["TREES"]))
        self.assertTrue(category_match("trees", ["TREE"]))
        self.assertTrue(category_match("city", ["CITIES"]))
        self.assertTrue(category_match("party", ["PARTIES"]))
        self.assertTrue(category_match("parties", ["PARTIES"]))

        # False-positive rejection
        false_cases = [
            ("", ["PLANETS"]),
            ("   ", ["PLANETS"]),
            ("the", ["PLANETS"]),
            ("plan", ["PLANETS"]),
            ("planetary", ["PLANETS"]),
            ("planetses", ["PLANETS"]),
            ("solar", ["SOLAR SYSTEM"]),
            ("system", ["SOLAR SYSTEM"]),
            ("tea", ["COFFEE", "COFFEE DRINKS"]),
            ("citys", ["CITIES"]),
            ("berri", ["BERRIES"]),
            ("chess piecez", ["CHESS PIECES"]),
            ("types of", ["TYPES OF CLOUDS"]),
        ]
        for word, names in false_cases:
            with self.subTest(word=word, names=names):
                self.assertFalse(category_match(word, names))

    def test_all_categories_file_entries_match_self(self):
        for names, _ in vp.load_categories():
            for alias in names:
                self.assertTrue(category_match(alias, names))
                self.assertTrue(category_match(alias.lower(), names))
                self.assertTrue(category_match(f"the {alias.lower()}!", names))


class SettingsTokenPropertyTests(unittest.TestCase):
    """Token round-trip bijectivity, legacy 9-digit migration, and malformed rejection."""

    def test_round_trip_500_random_combinations(self):
        rng = random.Random(20260403)
        base_defaults = {k: prefs.defaults(k) for k in prefs.PUBLIC}
        profile_table = {k: prefs.profiles(k) for k in prefs.PUBLIC}

        for idx in range(500):
            seed = f"seed-{idx:03d}"
            conf = copy.deepcopy(base_defaults)
            for k in prefs.PUBLIC:
                conf[k].update(rng.choice(profile_table[k]))
            tok = prefs.token(seed, conf)
            decoded_seed, decoded_conf = prefs.load_token(tok, copy.deepcopy(base_defaults))
            self.assertEqual(decoded_seed, seed)
            self.assertEqual(decoded_conf, conf)
            # Re-encoding produces the identical token (bijective on canonical seed + puzzle options)
            self.assertEqual(prefs.token(decoded_seed, decoded_conf), tok)

    def test_legacy_9_digit_migration(self):
        base = {k: prefs.defaults(k) for k in prefs.PUBLIC}
        # Legacy positions 6 and 7 (trails, ladder) are dropped; index 8 becomes index 6 (five).
        seed, conf = prefs.load_token("daily-1.400003991", base)
        self.assertEqual(seed, "daily-1")
        seed2, conf2 = prefs.load_token("daily-1.4000031", base)
        self.assertEqual(seed, seed2)
        self.assertEqual(conf, conf2)
        self.assertEqual(prefs.token(seed, conf), "daily-1.4000031")

    def test_malformed_tokens_rejected(self):
        base = {k: prefs.defaults(k) for k in prefs.PUBLIC}
        bad_tokens = [
            "",
            ".0000000",
            "-leadingdash",
            "has space",
            "a" * 25,  # exceeds 24-char BASE limit
            "valid.",  # empty suffix with dot
            "valid.000",  # wrong suffix length
            "valid.00000000",  # 8 digits (neither 7 nor 9)
            "valid.0000000000",  # 10 digits
            "valid.zzzzzzz",  # out-of-range profile indices
            "valid.000000!",  # non-base36 digit
            "valid.0.0",  # extra dot
        ]
        for bad in bad_tokens:
            with self.subTest(token=bad):
                with self.assertRaises(ValueError):
                    prefs.load_token(bad, base)


class HintSoundnessTests(unittest.TestCase):
    """Soundness, non-mutation, non-spoiler, and dead-end detection for hints.suggest."""

    @staticmethod
    def _snapshot(g: Game):
        return copy.deepcopy(vars(g))

    def test_hints_all_10_games_modes_non_mutating_and_no_spoilers(self):
        for kind in vp.ALL_GAMES:
            for level in prefs.LEVELS:
                # Cover default size plus one alternate size where available.
                sizes = list(dict.fromkeys((prefs.SEED_SIZES[kind][0], prefs.SIZES[kind][0])))
                for size in sizes:
                    with self.subTest(game=kind, size=size, difficulty=level):
                        g = Game(kind, f"hs-{kind}-{size}-{level}", {"size": size, "difficulty": level})
                        g.elapsed = 12.5
                        before = self._snapshot(g)
                        result = hints.suggest(g)
                        after = self._snapshot(g)

                        self.assertEqual(before, after, f"hints.suggest mutated {kind}")
                        self.assertIsInstance(result, tuple)
                        self.assertEqual(len(result), 2)
                        self.assertTrue(all(isinstance(s, str) and s for s in result))
                        self.assertTrue(
                            result[1].endswith("?"),
                            f"expected coaching question for {kind} {level}, got {result!r}",
                        )
                        joined = " ".join(result).upper()
                        # Never reveal the solution/answer directly
                        if kind == "five":
                            self.assertNotIn(g.answer, joined)
                        elif kind == "link":
                            for name in g.names:
                                self.assertNotIn(name, joined)
                        elif kind == "ladder":
                            for word, _ in g.rungs:
                                self.assertNotIn(word, joined)
                        elif kind == "trails":
                            for word in g.words:
                                self.assertNotIn(word, joined)
                        else:
                            self.assertNotRegex(
                                joined,
                                r"CROWN AT|[A-J]\d+ = |MERGE [A-Z]\d|MOVE (UP|DOWN|LEFT|RIGHT)",
                            )
        # Hints reflect actual board state rather than returning a fixed generic string.
        gb = Game("binary", "demo-42", {"size": 6})
        first_hint = hints.suggest(gb)
        move = p.binary_hint(gb.board, gb.links)
        gb.board[move[0]] = move[1]
        self.assertNotEqual(hints.suggest(gb), first_hint)

    def test_hints_flag_contradictions_and_dead_ends(self):
        # 1. Binary contradiction (place wrong value on an empty cell)
        gb = Game("binary", "dead-bin", {"size": 6})
        empty = next(i for i, v in enumerate(gb.board) if v == 0)
        gb.board[empty] = 3 - gb.solution[empty]
        before = self._snapshot(gb)
        res = hints.suggest(gb)
        self.assertEqual(before, self._snapshot(gb))
        self.assertTrue(any(w in " ".join(res).lower() for w in ("check", "broken", "undo", "no finish")))

        # 2. Sudoku contradiction (place wrong digit on an empty cell)
        gs = Game("sudoku", "dead-sud", {"size": 6})
        empty = next(i for i, v in enumerate(gs.board) if v == 0)
        gs.board[empty] = (gs.solution[empty] % 6) + 1
        before = self._snapshot(gs)
        res = hints.suggest(gs)
        self.assertEqual(before, self._snapshot(gs))
        self.assertTrue(any(w in " ".join(res).lower() for w in ("check", "broken", "undo", "no finish")))

        # 3. Crowns contradiction (place crown on wrong cell / adjacent conflict)
        gc = Game("crowns", "dead-cr", {"size": 5})
        gc.board[0] = 2
        gc.board[1] = 2
        before = self._snapshot(gc)
        res = hints.suggest(gc)
        self.assertEqual(before, self._snapshot(gc))
        self.assertIn("check", " ".join(res).lower())
        self.assertTrue(res[1].endswith("?"))

        # 4. Patches dead end (cover a non-solution rectangle that blocks remaining clues)
        gp = Game("patches", "dead-pa", {"size": 4, "difficulty": "Hard"})
        # Pick a clue with area >= 2 and place a fake piece overlapping cells needed elsewhere
        clue_cell = next(i for i, (a, _) in gp.labels.items() if a and a >= 2)
        gp.pieces = [frozenset([clue_cell])]
        before = self._snapshot(gp)
        res = hints.suggest(gp)
        self.assertEqual(before, self._snapshot(gp))
        self.assertTrue(res[1].endswith("?"))
        # Force an unsolvable state by blocking all cells around another clue
        other_clue = next(i for i in gp.labels if i != clue_cell)
        gp.pieces = [frozenset(range(16)) - {other_clue}]
        res_dead = hints.suggest(gp)
        self.assertTrue(res_dead[1].endswith("?"))
        self.assertIn("lost all ways", " ".join(res_dead).lower())

        # 5. Circuit dead end (wall off top row from bottom half)
        gz = Game("circuit", "dead-ci", {"size": 4})
        gz.path = [4, 5, 6, 7]
        gz.labels = {4: 1, 15: 2}
        gz.solution = [4, 0, 1, 2, 3, 7, 6, 5, 9, 8, 12, 13, 14, 10, 11, 15]
        gz.walls = set()
        before = self._snapshot(gz)
        res = hints.suggest(gz)
        self.assertEqual(before, self._snapshot(gz))
        self.assertTrue(res[1].endswith("?"))
        self.assertIn("cannot finish", " ".join(res).lower())

        # 6. Fusion dead end (disconnected tiles)
        gf = Game("fusion", "dead-fu", {"size": 4})
        gf.board = [2] + [0] * 14 + [2]
        before = self._snapshot(gf)
        res = hints.suggest(gf)
        self.assertEqual(before, self._snapshot(gf))
        self.assertTrue(res[1].endswith("?"))
        self.assertIn("undo", " ".join(res).lower())

        # 7. Trails dead end (trace prefix that matches no target word cover)
        gt = Game("trails", "dead-tr", {"size": 4})
        # Find two adjacent cells whose 2-letter prefix isn't the prefix of any target word
        prefixes = {w[:2] for w in gt.words}
        bad_pair = None
        for a in range(16):
            for b in vp._ortho_neighbors(a, 4):
                if gt.board[a] + gt.board[b] not in prefixes:
                    bad_pair = [a, b]
                    break
            if bad_pair:
                break
        if bad_pair is not None:
            gt.path = bad_pair
            before = self._snapshot(gt)
            res = hints.suggest(gt)
            self.assertEqual(before, self._snapshot(gt))
            self.assertTrue(res[1].endswith("?"))
            self.assertIn("cannot finish", " ".join(res).lower())


class DifficultyTests(unittest.TestCase):
    def test_same_seed_ratings_and_mechanics(self):
        for kind in vp.ALL_GAMES:
            with self.subTest(kind=kind):
                easy = None
                for level in prefs.LEVELS:
                    g = Game(kind, "2025-01-01", {
                        "size": prefs.SIZES[kind][0], "difficulty": level,
                    })
                    metrics = vp.verify_instance(g)["metrics"]
                    self.assertEqual(vp.difficulty_error(g, metrics, easy), "")
                    easy = metrics

    def test_lower_rating_fails_and_tie_passes(self):
        g = Game("binary", "ties", {"size": 4, "difficulty": "Hard"})
        metrics = vp.verify_instance(g)["metrics"]
        self.assertEqual(vp.difficulty_error(g, metrics, metrics), "")
        tougher = {**metrics, "deduction_rounds": metrics["deduction_rounds"] + 1}
        self.assertIn("below Easy", vp.difficulty_error(g, metrics, tougher))

    def test_dates_and_named_seeds_are_both_checked(self):
        suite = vp.run_suite(("five",), seeds_override=2, dates=3, check_difficulty=True)
        self.assertFalse(suite["failures"])
        self.assertEqual([r["valid"] for r in suite["results"]], [5] * 6)


class GenerationTests(unittest.TestCase):
    def test_all_modes_match_daily_snapshot(self):
        # Captured from 378f2b4. Check the aggregate per game so a changed
        # puzzle is caught even if it still passes every rule check.
        from hashlib import sha256
        from bench.puzzle_bench import state_sha256

        expected = {
            "binary": "b99a97dae336c533cec6ff0c37afceb96c75518dc4b6b2fbc55e4d205e11d79d",
            "sudoku": "19fa3f6ae336e10e4d12553662ea817337b9436a165e28a7f71e11c9f0eb3565",
            "crowns": "b53953bb38efa52d95eb8f169cc2202b039476dc561eff1b941771e0a9dc709a",
            "patches": "f0998280b8efaa40bbe2ec070b548ade7f09e7d0b951894cba3be123a44f95bd",
            "circuit": "c6a91a42c9c523a32c3200bb2b77476b4d1e327ddce5a390401821240fe02d2e",
            "fusion": "981674adc179ee69a6bf41b3698318a63a1b809dfe9444712899945fe009248c",
            "trails": "7a6dab1c978b7534798cbb40971edecc507ece5e2a9e9319cc1bef5685477602",
            "ladder": "4b06758f75f3363b1e087a3c1cc9fc17a840a5dba59aae2c627cadc8a5c32e3a",
            "five": "2cb733c5ca0faa9a81d8565c8b42c8e8e59f017b3690ae7e956c1fa596e3bdef",
            "link": "ac3ce4f58f315ab60baccce0cdcf98f37f6330cc54613975babdad2f55a7fa2e",
        }
        for kind in vp.ALL_GAMES:
            with self.subTest(game=kind):
                digest = sha256()
                for n in prefs.SIZES[kind]:
                    for level in prefs.LEVELS:
                        g = Game(kind, "2025-01-18", {"size": n, "difficulty": level})
                        digest.update(bytes.fromhex(state_sha256(g)))
                self.assertEqual(digest.hexdigest(), expected[kind])

    def test_sudoku_clue_deletions_against_all_four_by_four_completions(self):
        # All 288 completions are cheap enough to filter directly. This checks
        # individual clue decisions, including rejected deletions and ties.
        solutions, _ = vp.solve_sudoku_dlx([0] * 16, 4, limit=289)
        self.assertEqual(len(solutions), 288)
        rng = random.Random(134)
        for solution in solutions:
            order = rng.sample(range(16), 16)
            board = list(solution)
            for i in order:
                board[i] = 0
                if any(other[i] != solution[i] and all(
                    not v or v == other[j] for j, v in enumerate(board)
                ) for other in solutions):
                    board[i] = solution[i]
            self.assertEqual(p._sudoku_clues(solution, order, 4, 16), board)

    def test_binary_greedy_deletions(self):
        # Replay the same random choices but test every change by full
        # single-line deduction, without the generator's early exit.
        for n in (4, 6):
            for hard in (False, True):
                rng = random.Random(n)
                actual = p.binary_grid(random.Random(n), n, hard)
                edges = [(i, j) for i in range(n * n)
                         for j in sorted(vp._ortho_neighbors(i, n)) if i < j]
                best = None
                for _ in range(4 if hard else 1):
                    solution = next(p.binary_search([0] * (n * n), {}, rng))
                    board = list(solution)
                    links = {(i, j): solution[i] == solution[j]
                             for i, j in rng.sample(edges, n * n // 4 + 1)}
                    for i in rng.sample(range(n * n), n * n):
                        board[i] = 0
                        if not vp.check_binary_human_solvable(board, links, n)[0]:
                            board[i] = solution[i]
                        if not hard and board.count(0) >= (30 if n == 6 else 10):
                            break
                    if hard:
                        for edge in list(links):
                            value = links.pop(edge)
                            if not vp.check_binary_human_solvable(board, links, n)[0]:
                                links[edge] = value
                    _, rounds, _ = vp.check_binary_human_solvable(board, links, n)
                    score = rounds * 3 + board.count(0) - len(links)
                    if best is None or score > best[0]:
                        best = score, (board, solution, links)
                self.assertEqual(actual, best[1])
                self.assertEqual(list(actual[2]), list(best[1][2]))


if __name__ == "__main__":
    unittest.main()
