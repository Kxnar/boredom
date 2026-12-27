"""Archive challenges using dated puzzles and answer facts."""

import copy
import re
import threading
import unicodedata

from . import archive
from . import puzzles as p
from .games import Game, category_match

WORDS = {
    "link": "Guess the category. Each miss reveals another clue.",
    "ladder": "Solve clues, swap rows, then solve the ends.",
}
_TEMPLATE_LOCK = threading.Lock()
_TEMPLATES = {}


def category_answers(phrase):
    # The shared word itself is a valid guess for a before/after category.
    plain = re.sub(r"\s*\([^()]*\)$", "", phrase)
    yield plain
    shared = re.search(
        r'(?:BEFORE|AFTER|MEANINGS OF|DEFINITIONS OF) ["“]([^"”]+)["”]', plain
    )
    if shared:
        yield shared[1]
    for prefix in (
        "THINGS ASSOCIATED WITH ",
        "THINGS FOUND IN ",
        "NAMES OF ",
        "PARTS OF ",
    ):
        if plain.startswith(prefix):
            yield plain[len(prefix) :]


def keyboard_text(text):
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()


class Remix(Game):
    is_remix = True

    def __init__(self, kind, day, value):
        n = value.get("size") or len(value["rungs" if kind == "ladder" else "rows"])
        self._setup(kind, day, {"size": n, "timer": True})
        self.day = day
        answer = value.get("answer")
        if kind == "link":
            self.targets = list(
                dict.fromkeys([answer.upper(), *category_answers(answer.upper())])
            )
            self.clues = value["clues"]
        elif kind == "ladder":
            self.middle = list(range(1, n - 1))
            self.rungs = value["rungs"]
            self.order = list(value["order"])
            self.solved = set()
            self.stage = "solve"
            self.pos = 1
        elif kind == "trails":
            self.board = list("".join(value["rows"]))
            self.solution = [list(path) for path in value["paths"]]
            self.words = [
                "".join(self.board[i] for i in path) for path in self.solution
            ]
            self.found = []
            self.pos = next(i for i, ch in enumerate(self.board) if ch != "·")
        elif kind == "binary" and "rows" in value:
            self.board = list(map(int, "".join(value["rows"])))
            self.links = value["links"].copy()
            self.solution = list(next(p.binary_search(self.board, self.links)))
            self.fixed = {i for i, v in enumerate(self.board) if v}
            self.pos = self.board.index(0)
        elif kind in ("binary", "sudoku"):
            self.solution = answer
            self.board = value["cells"].copy()
            self.links = {(a, b): same for a, b, same in value["links"]}
            self.fixed = {i for i, v in enumerate(self.board) if v}
            self.pos = self.board.index(0)
        elif kind == "crowns":
            self.solution = [r * n + c for r, c in enumerate(answer)]
            self.regions = value["regions"]
        elif kind == "circuit":
            self.solution = answer
            self.pos = answer[0]
            self.path = [self.pos]
            self.labels = {cell: i for i, cell in enumerate(value["numbers"], 1)}
            self.walls = {p.edge(a, b) for a, b in value["walls"]}
        elif kind == "patches":
            self.pieces = []
            self.solution = [p.rectangle(a, b, n) for a, b in answer[1]]
            self.labels = {i: (area, mark) for i, area, mark in value["labels"]}
        elif kind == "fusion":
            self.solution = [(a, b) for a, b, _ in answer[1]]
            self.board = value["cells"].copy()
            self.pos = self.solution[0][0]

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
            visible = len(self.clues) if self.done else len(self.guesses) + 1
            rows = [
                f"{i + 1}  {c}" if i < visible else f"{i + 1}  ···"
                for i, c in enumerate(self.clues)
            ]
            if self.done:
                rows.append(self.targets[0])
            return rows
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
            if not re.search("[A-Z0-9]", text):
                self.note = "Enter a category"
                return
            if text in self.guesses:
                self.note = "Already tried"
                return
            self.guesses.append(text)
            if category_match(
                keyboard_text(text), [keyboard_text(t) for t in self.targets]
            ):
                self.finish("won", f"Solved in {len(self.guesses)}")
            elif len(self.guesses) == len(self.clues):
                self.finish("lost", "Out of guesses")
            else:
                self.note = "Try again"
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
