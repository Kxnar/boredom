"""Original unranked challenges using dated answer facts and fresh clues."""

import copy
import re
import threading
from functools import lru_cache
from itertools import pairwise
from math import isqrt

from . import archive
from . import puzzles as p
from .games import Game, category_match

WORDS = {
    "link": "Guess a letter or the category. Eight misses.",
    "ladder": "Solve clues, swap rows, then solve the ends.",
}
_TEMPLATE_LOCK = threading.Lock()
_TEMPLATES = {}


@lru_cache(maxsize=1)
def _clues():
    return dict(
        line.split(":", 1)
        for line in (p.DATA / "clues.txt").read_text().splitlines()
    )


@lru_cache
def attacks(n):
    # A bit for every square excluded by placing a crown at this index.
    return [
        sum(
            1 << j
            for j in range(n * n)
            if i // n == j // n
            or i % n == j % n
            or (abs(i // n - j // n) == 1 and abs(i % n - j % n) == 1)
        )
        for i in range(n * n)
    ]


def territories(rng, n, queens):
    # Grow small territories around known targets. Non-touching targets
    # leave a connected background, initially owned by one random crown.
    blocked = attacks(n)

    def unique(groups):
        def search(options):
            if not options:
                yield True
                return
            # Place the most constrained remaining region first.
            mask = min(options, key=int.bit_count)
            rest = [v for v in options if v != mask]
            while mask:
                bit = mask & -mask
                mask ^= bit
                free = ~blocked[bit.bit_length() - 1]
                remaining = [v & free for v in rest]
                if all(remaining):
                    yield from search(remaining)

        solutions = search([sum(1 << i for i in group) for group in groups])
        next(solutions)
        return next(solutions, None) is None

    def connected(cells, start):
        seen = {start}
        todo = [start]
        while todo:
            for other in p.neighbors(todo.pop(), n):
                if other in cells and other not in seen:
                    seen.add(other)
                    todo.append(other)
        return seen == cells

    root = rng.randrange(n)
    regions = [root] * (n * n)
    for j, i in enumerate(queens):
        regions[i] = j
    groups = [{i} for i in queens]
    groups[root].update(set(range(n * n)) - set(queens))
    # Transfer one cell at a time. A move never disconnects the donor region
    # or admits a second solution.
    for _ in range(min(n, 8)):
        changed = False
        order = rng.sample(range(n), n)
        for k in sorted(order, key=lambda k: len(groups[k])):
            if len(groups[k]) >= n:
                continue
            candidates = sorted(
                {
                    j
                    for i in groups[k]
                    for j in p.neighbors(i, n)
                    if j not in queens and len(groups[regions[j]]) > len(groups[k]) + 1
                }
            )
            rng.shuffle(candidates)
            for j in candidates:
                donor = regions[j]
                groups[donor].remove(j)
                groups[k].add(j)
                if connected(groups[donor], queens[donor]) and unique(groups):
                    regions[j] = k
                    changed = True
                    break
                groups[k].remove(j)
                groups[donor].add(j)
        if not changed:
            break
    return regions


def grid_clues(rng, solution, binary):
    links = {}
    n = isqrt(len(solution))
    if binary:
        edges = [(i, j) for i in range(n * n) for j in p.neighbors(i, n) if i < j]
        links = {
            (i, j): solution[i] == solution[j] for i, j in rng.sample(edges, n * n // 4)
        }
    board = solution.copy()
    for i in rng.sample(range(n * n), n * n):
        board[i] = 0
        if binary:
            forced = p.deduction_rating(board, links)
        else:
            answers = p.sudokus(board)
            next(answers)
            forced = next(answers, None) is None
        if not forced:
            board[i] = solution[i]
        if board.count(0) >= (n * n * 4 // 5 if binary else 24):
            break
    return board, links


class Remix(Game):
    def __init__(self, kind, day, value):
        rng = p.seeded("archive-1-" + day, kind)
        if isinstance(value, dict):
            n = len(value["rungs" if kind == "ladder" else "rows"])
        elif kind == "crowns":
            n = len(value)
        elif kind in ("circuit", "binary", "sudoku"):
            n = isqrt(len(value))
        elif kind == "trails":
            n = isqrt(sum(map(len, value)) - 1) + 1
        elif kind in ("fusion", "patches"):
            n = value[0]
        else:
            n = len(value) if kind == "ladder" else 5
        self._setup(kind, day, {"size": n, "timer": True})
        self.day = day
        if kind == "link":
            self.targets = [value.upper()]
            self.misses = 0
        elif kind == "ladder":
            self.middle = list(range(1, n - 1))
            if isinstance(value, dict):
                self.rungs = value["rungs"]
                self.order = list(value["order"])
            else:
                clues = _clues()
                self.rungs = []
                for word in value:
                    clue = clues.get(word.lower())
                    if not clue:
                        letters = list(word)
                        rng.shuffle(letters)
                        mixed = "".join(letters)
                        clue = "Anagram of " + (
                            mixed if mixed != word else word[1:] + word[:1]
                        )
                    self.rungs.append((word, clue))
                self.order = rng.sample(self.middle, len(self.middle))
            if len(self.middle) > 2 and self.order in (self.middle, self.middle[::-1]):
                self.order[0], self.order[1] = self.order[1], self.order[0]
            self.solved = set()
            self.stage = "solve"
            self.pos = 1
        elif kind == "trails" and isinstance(value, dict):
            self.board = list("".join(value["rows"]))
            self.solution = [list(path) for path in value["paths"]]
            self.words = [
                "".join(self.board[i] for i in path) for path in self.solution
            ]
            self.found = []
            self.pos = next(i for i, ch in enumerate(self.board) if ch != "·")
        elif kind == "binary" and isinstance(value, dict):
            self.board = list(map(int, "".join(value["rows"])))
            self.links = value["links"].copy()
            self.solution = list(next(p.binary_search(self.board, self.links)))
            self.fixed = {i for i, v in enumerate(self.board) if v}
            self.pos = self.board.index(0)
        elif kind == "trails":
            self.words = value.copy()
            rng.shuffle(self.words)
            self.solution = []
            self.board = ["·"] * (n * n)
            self.found = []
            route = p.weave(rng, n)
            for word in self.words:
                path, route = route[: len(word)], route[len(word) :]
                self.solution.append(path)
                for cell, letter in zip(path, word):
                    self.board[cell] = letter
            self.pos = next(i for i, ch in enumerate(self.board) if ch != "·")
        elif kind in ("binary", "sudoku"):
            self.solution = value
            self.board, self.links = grid_clues(rng, value, kind == "binary")
            self.fixed = {i for i, v in enumerate(self.board) if v}
            self.pos = self.board.index(0)
        elif kind == "crowns":
            self.solution = [r * n + c for r, c in enumerate(value)]
            self.regions = territories(rng, n, self.solution)
        elif kind == "circuit":
            self.solution = value
            self.pos = value[0]
            self.path = [self.pos]
            stops = [0] + sorted(rng.sample(range(2, n * n - 2), n)) + [n * n - 1]
            self.labels = {value[i]: k + 1 for k, i in enumerate(stops)}
            used = {p.edge(i, j) for i, j in pairwise(value)}
            spare = [
                (i, j)
                for i in range(n * n)
                for j in p.neighbors(i, n)
                if i < j and (i, j) not in used
            ]
            self.walls = set(rng.sample(spare, min(len(spare), n + 2)))
        elif kind == "patches":
            self.pieces = []
            self.solution = [p.rectangle(a, b, n) for a, b in value[1]]
            self.labels = {
                rng.choice(sorted(box)): (len(box), p.shape(box, n))
                for box in self.solution
            }
        elif kind == "fusion":
            # Use the merge tree with new tile values and a wildcard.
            self.solution = [(a, b) for a, b, _ in value[1]]
            # Equal halves at every fork work even if the published route
            # used special addition tiles that don't exist in Fusion.
            depths = {self.solution[-1][1]: 0}
            for a, b in reversed(self.solution):
                depths[a] = depths[b] = depths[b] + 1
            power = max(depths.values()) + 1
            for i, depth in depths.items():
                self.board[i] = 1 << (power - depth)
            self.pos = self.solution[0][0]
            self.board[self.pos] = -1

    @property
    def typing(self):
        return self.kind in WORDS

    def trace(self, i):
        if self.kind != "trails":
            return super().trace(i)
        if self.board[i] == "·" or any(i in path for path in self.found):
            self.note = "Choose an unused letter"
            return
        if i in self.path:
            if not self.options["trim"]:
                return
            self.remember()
            self.path = self.path[: self.path.index(i) + 1]
            return
        if self.path and i not in p.neighbors(self.path[-1], self.n):
            self.note = "Choose a neighbouring tile"
            return
        self.remember()
        self.path.append(i)
        word = "".join(self.board[j] for j in self.path)
        if word in self.words and word not in self.found_words():
            self.found.append(self.path)
            self.path = []
            if len(self.found) == len(self.words):
                self.finish("won", "All words found")
        elif len(self.path) >= max(map(len, self.words)):
            self.note = "Try again · Backspace to trim"

    def prompt(self):
        if self.kind == "link":
            phrase = "".join(
                "_"
                if not self.done
                and c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
                and c not in self.guesses
                else c
                for c in self.targets[0]
            )
            return [
                phrase,
                f"{8 - self.misses} misses left",
                "Tried  " + " ".join(self.guesses),
            ]
        rows = []
        for i in range(self.n):
            idx = self.row_id(i)
            word = self.rungs[idx][0]
            if i in (0, self.n - 1) and self.stage != "ends":
                label = "Locked"
            else:
                label = word if idx in self.solved else " ".join("_" * len(word))
            rows.append(f"{'>' if i == self.pos else ' '} {i + 1}  {label}")
        if not self.done:
            rows.append(self.ladder_clue())
        return rows

    def ladder_clue(self):
        if self.stage == "sort":
            return "Swap two rows (e.g. 2 4)"
        return self.rungs[self.row_id(self.pos)][1]

    def ladder_move(self, text):
        if self.stage == "sort":
            pair = re.fullmatch(r"(REORDER )?([1-9]) ([1-9])", text)
            if pair:
                a, b = int(pair[2]) - 1, int(pair[3]) - 1
                if a != b and a in self.middle and b in self.middle:
                    self.select_row(a)
                    self.select_row(b, insert=bool(pair[1]))
                    return
            self.note = self.ladder_clue()
            return
        if text.isdigit() and len(text) == 1:
            i = int(text) - 1
            if i in self.active_rows() and self.row_id(i) not in self.solved:
                self.select_row(i)
                return
        self.entry = text
        self.submit()
        if self.done:
            self.finish("won", "Ladder solved")
        elif self.stage == "sort" and self.order in (self.middle, self.middle[::-1]):
            self.stage = "ends"
            self.pos = 0

    def guess(self, text):
        text = text.strip().upper()
        self.note = ""
        if self.kind == "link":
            if not re.search("[A-Z]", text):
                self.note = "Enter a letter or category"
                return
            if text in self.guesses:
                self.note = "Already tried"
                return
            if len(text) > 1 and category_match(text, self.targets):
                self.finish("won", "Category solved")
                return
            if len(text) == 1:
                self.guesses.append(text)
            if len(text) > 1 or text not in self.targets[0]:
                self.misses += 1
                if self.misses == 8:
                    self.finish("lost", "Out of guesses")
                else:
                    self.note = "Try again"
            elif not set(re.findall("[A-Z]", self.targets[0])) - set(self.guesses):
                self.finish("won", f"Revealed in {len(self.guesses)} letters")
        else:
            self.ladder_move(text)

    def key(self, k):
        if not self.typing:
            return super().key(k)
        if k == "enter":
            self.guess(self.entry)
            self.entry = ""
        elif k == "backspace":
            self.entry = self.entry[:-1]
        elif (
            len(k) == 1
            and k.isascii()
            and (k.isalnum() or k == " ")
            and len(self.entry) < (120 if self.kind == "link" else 18)
        ):
            self.entry += k.upper()
            self.note = ""


def open_game(day, kind):
    value = archive.lookup(day, kind)
    if value is None:
        raise ValueError("That puzzle is unavailable.")
    key = (day, kind, repr(value))
    with _TEMPLATE_LOCK:
        template = _TEMPLATES.get(key)
    if template is None:
        template = Remix(kind, day, value)
        with _TEMPLATE_LOCK:
            if len(_TEMPLATES) >= 64:
                _TEMPLATES.pop(next(iter(_TEMPLATES)))
            _TEMPLATES[key] = template
    return copy.deepcopy(template)
