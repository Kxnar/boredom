import itertools
import re
from collections import Counter
from copy import deepcopy
from dataclasses import dataclass

from . import puzzles as p
from .settings import defaults

# Stable command, display name, dashboard description, rules
GAMES = {
    "binary": (
        "Binairo+",
        "Balance the sky",
        "Balance the symbols in each row and column.|Never place three identical symbols in a row.|Identical rows and columns are allowed.|= joins matching cells. × joins opposite cells.|Small dots mark fixed clues. Red shows conflicts.|i explains a forced move. c checks the board.",
    ),
    "crowns": (
        "Crowns",
        "One ruler per region",
        "Place one crown per row, column and colour.|Crowns cannot touch, even diagonally.|Cycle empty, exclusion mark, crown, empty.|Right-click or press 2 to place a crown directly.",
    ),
    "circuit": (
        "Circuit",
        "Trace a single path",
        "Start at 1. Visit every square exactly once,|passing the numbers in order and ending at the last.|Move horizontally or vertically. Avoid walls.|Drag, click or use arrows to draw the path.|Return to a visited cell to trim the line.",
    ),
    "patches": (
        "Patchwork",
        "Cut the grid into boxes",
        "Cover the board with non-overlapping rectangles.|Each needs exactly one clue giving its area.|Match the outline. ▭ wide, ▯ tall, □ square.|Choose opposite corners or drag across a box.|Select a finished box to remove it.",
    ),
    "sudoku": (
        "Mini Sudoku",
        "Complete every box",
        "Use each digit once in every row, column|and outlined box. Dots mark fixed clues.|Type a digit, use the number bar, or click to cycle.|m toggles pencil marks. c checks on demand.",
    ),
    "fusion": (
        "Fusion",
        "Merge down to one",
        "Combine two equal neighbours into their sum.|Select the source, then its destination. Or drag.|Only horizontal and vertical moves are legal.|×2 doubles any neighbour. Gaps stay empty.|Finish with one tile. Undo to escape a dead end.",
    ),
    "trails": (
        "Word Trails",
        "Trace hidden words",
        "Find the hidden words using every tile.|Trace horizontally or vertically, turning as needed.|Click or drag, or move and press Space per letter.|Each word is as long as one row.|Backspace trims. Undo can recover a previous word.|i suggests how to reason about the paths.",
    ),
    "ladder": (
        "Ladder",
        "Change one letter",
        "Solve the middle clues in any order. Select a row,|type its answer and press Enter to check it.|Then arrange the answers one letter apart.|Select two rows to swap. Either direction works.|Finally solve the two end clues to finish.",
    ),
    "link": (
        "Link",
        "Find the common thread",
        "Guess the category or a word linking the clues.|For example, tea and egg can both precede cup.|Each miss reveals a clue. You have five tries.|Use the letter count as a guide. Aliases count too.|Press Enter on a blank line to pass.",
    ),
    "five": (
        "Five",
        "Crack the hidden word",
        "Guess a word matching the number of tiles.|Green means correct. [Amber] means wrong spot.|Plain letters are absent or extra copies.|Each copy can earn colour only once.|i suggests a way to narrow the possibilities.|100 points in 1–3 tries, then 10 less per try.",
    ),
}
ALIASES = {
    "tango": "binary",
    "binairo": "binary",
    "queens": "crowns",
    "zip": "circuit",
    "patchwork": "patches",
    "minisudoku": "sudoku",
    "sumbreak": "fusion",
    "wend": "trails",
    "crossclimb": "ladder",
    "pinpoint": "link",
    "wordle": "five",
}
DIRS = {"up": (-1, 0), "down": (1, 0), "left": (0, -1), "right": (0, 1)}
VIM = {"h": "left", "j": "down", "k": "up", "l": "right"}


@dataclass
class Stroke:
    key: str
    value: int
    erase_note: bool = False
    recorded: bool = False


class Game:
    def __init__(self, kind, seed, options=None):
        self._setup(kind, seed, options)
        self._generate(kind, seed, self.n)

    def _setup(self, kind, seed, options):
        self.options = defaults(kind) | (options or {})
        self.n = self.options["size"]
        self.hard = self.options["difficulty"] == "Hard"
        self.attempts = self.options.get("attempts", 6)
        self.elapsed = 0
        self.pencil = {}
        self.checked = set()
        self.kind = kind
        self.seed = seed
        self.pos = 0
        self.done = ""
        self.outcome = None
        self.on_finish = None
        self.note = ""
        self.history = []
        self.stroke = None
        self.pick = None
        self.entry = ""
        self.guesses = []
        self.path = []
        self.board = [0] * (self.n**2)
        self.links = {}

    def _generate(self, kind, seed, n):
        rng = p.seeded(seed, kind)
        if kind in ("binary", "sudoku"):
            self.board, self.solution, self.links = p.fill_grid(
                rng, kind == "binary", n, self.hard
            )
            self.fixed = {i for i, v in enumerate(self.board) if v}
            self.pos = next(i for i, v in enumerate(self.board) if not v)
        elif kind == "crowns":
            self.regions, self.solution = p.rated_crowns(rng, n, self.hard)
        elif kind == "circuit":
            self.solution, self.labels, self.walls = p.circuit(rng, n, self.hard)
            self.pos = self.solution[0]
            self.path = [self.pos]
        elif kind == "patches":
            self.labels, self.solution = (
                p.hard_patches(rng, n) if self.hard else p.patches(rng, n)
            )
            self.pieces = []
        elif kind == "fusion":
            self.board, self.solution = p.fusion(rng, n, self.hard)
            self.pos = next(i for i, v in enumerate(self.board) if v)
        elif kind == "trails":
            route = p.weave(rng, n)
            self.words = rng.sample(p.answers(n), n)
            if self.hard:

                def bends(path):
                    return sum(p.turns(path[i : i + n]) for i in range(0, n * n, n))

                route = max([route] + [p.weave(rng, n) for _ in range(10)], key=bends)
                self.words = min(
                    [self.words] + [rng.sample(p.answers(n), n) for _ in range(20)],
                    key=lambda words: len(set("".join(words))),
                )
            self.solution = [route[i : i + n] for i in range(0, n * n, n)]
            for i, c in zip(route, "".join(self.words)):
                self.board[i] = c
            self.found = []
        elif kind == "five":
            self.answer = rng.choice(p.wordle_answers(n))
        elif kind == "link":
            self.names, self.examples = p.categories(rng)
        elif kind == "ladder":
            self.rungs = p.ladder(rng, n)
            self.middle = list(range(1, n - 1))
            self.order = rng.sample(self.middle, n - 2)
            if self.order in (self.middle, self.middle[::-1]):
                self.order[0], self.order[1] = self.order[1], self.order[0]
            if self.hard:
                self.order = max(
                    [self.order] + [rng.sample(self.middle, n - 2) for _ in range(16)],
                    key=lambda l: sum(abs(a - b) > 1 for a, b in itertools.pairwise(l)),
                )
            self.solved = set()
            self.stage = "solve"
            self.pos = 1

    def finish(self, outcome, message):
        if self.outcome is None:
            self.outcome, self.done = outcome, message
            if self.on_finish:
                self.on_finish(self)

    @property
    def typing(self):
        return (
            self.kind in ("five", "link")
            or self.kind == "ladder"
            and self.stage != "sort"
        )

    def remember(self):
        if self.stroke is not None:
            if self.stroke.recorded:
                return
            self.stroke.recorded = True
        self.history.append(
            {
                k: deepcopy(v)
                for k, v in vars(self).items()
                if k
                in (
                    "board",
                    "path",
                    "pieces",
                    "found",
                    "pos",
                    "pick",
                    "order",
                    "stage",
                    "pencil",
                )
            }
        )
        if len(self.history) > 500:
            self.history.pop(0)

    def undo(self):
        if self.history:
            self.__dict__.update(self.history.pop())
            if self.kind == "circuit":
                self.pos = self.path[-1]
            self.pick = None
            self.note = ""
        else:
            self.note = "Nothing to undo"

    def attacked(self):
        n = self.n
        return {
            i
            for q, v in enumerate(self.board)
            if v == 2
            for i, x in enumerate(self.board)
            if not x
            and (
                i // n == q // n
                or i % n == q % n
                or self.regions[i] == self.regions[q]
                or max(abs(i // n - q // n), abs(i % n - q % n)) <= 1
            )
        }

    def errors(self, visible=False):
        n = self.n

        def enabled(k):
            return not visible or self.options[k]

        if visible and self.kind in ("sudoku", "crowns") and not enabled("conflicts"):
            return self.checked

        b = self.board
        bad = set()
        if self.kind == "crowns":
            queens = [i for i, v in enumerate(b) if v == 2]
            for i in queens:
                for j in queens:
                    if i != j and (
                        i // n == j // n
                        or i % n == j % n
                        or self.regions[i] == self.regions[j]
                        or max(abs(i // n - j // n), abs(i % n - j % n)) == 1
                    ):
                        bad.update((i, j))
        elif self.kind == "binary":
            for (a, c), eq in self.links.items():
                if enabled("relations") and b[a] and b[c] and (b[a] == b[c]) != eq:
                    bad.update((a, c))
            for row in p.lines(n):
                s = tuple(b[i] for i in row)
                for j in range(n - 2):
                    if enabled("triples") and s[j] and s[j] == s[j + 1] == s[j + 2]:
                        bad.update(row[j : j + 3])
                for v in (1, 2):
                    if enabled("balance") and s.count(v) > n // 2:
                        bad.update(i for i in row if b[i] == v)
        elif self.kind == "sudoku":
            bad.update(
                i
                for i, v in enumerate(b)
                if v and any(v == b[j] for j in p.sudoku_peers(n)[i])
            )
        return bad | self.checked if visible else bad

    def validate(self, manual=False):
        if self.kind not in ("binary", "crowns", "sudoku"):
            return
        complete = (
            self.board.count(2) == self.n if self.kind == "crowns" else all(self.board)
        )
        if not manual and (not self.options["auto"] or not complete):
            return
        bad = self.errors()
        if complete and not bad:
            self.finish("won", "Solved")
        elif manual:
            self.checked = bad
            self.note = "Conflicts highlighted" if bad else "No conflicts so far"

    def set_cell(self, i, value):
        if i in getattr(self, "fixed", ()):
            self.note = "Fixed clue"
            return
        self.checked.clear()
        if (
            self.kind == "sudoku"
            and self.options["notes"]
            and not self.board[i]
            and value
        ):
            self.remember()
            self.pencil.setdefault(i, set()).symmetric_difference_update([value])
            return
        if self.board[i] == value and not self.pencil.get(i):
            return
        self.remember()
        self.pencil.pop(i, None)
        self.board[i] = value
        if self.kind == "sudoku" and self.options["prune"] and value:
            for j in p.sudoku_peers(self.n)[i]:
                if j in self.pencil:
                    self.pencil[j].discard(value)
        self.validate()

    def trace(self, i):
        if self.kind == "trails" and any(i in cells for cells in self.found):
            self.note = "Already used"
            return
        if i in self.path:
            if i != self.path[-1] and self.options["trim"]:
                self.remember()
                self.path = self.path[: self.path.index(i) + 1]
            return
        if self.path and i not in p.neighbors(self.path[-1], self.n):
            self.note = "Choose a neighbouring tile"
            return
        if self.kind == "circuit":
            if p.edge(self.path[-1], i) in self.walls:
                self.note = "Wall"
                return
            need = 1 + sum(j in self.labels for j in self.path)
            if self.labels.get(i, need) != need:
                self.note = f"Visit {need} first"
                return
            if (
                self.labels.get(i) == len(self.labels)
                and len(self.path) != self.n**2 - 1
            ):
                self.note = "Leave the last number for the end"
                return
        self.remember()
        self.path.append(i)
        if self.kind == "circuit" and len(self.path) == self.n**2:
            self.finish("won", "Connected")
        elif self.kind == "trails" and len(self.path) == self.n:
            word = "".join(self.board[j] for j in self.path)
            if word in self.words and word not in self.found_words():
                self.found.append(self.path)
                if len(self.found) == self.n:
                    self.done = "All words found"
            else:
                self.note = f"{word} is not a target"
            self.path = []

    def found_words(self):
        return ["".join(self.board[j] for j in path) for path in self.found]

    def box(self, i):
        if self.pick is None:
            for cells in self.pieces:
                if i in cells:
                    self.remember()
                    self.pieces.remove(cells)
                    return
            self.pick = i
            return
        cells = p.rectangle(self.pick, i, self.n)
        self.pick = None
        clues = [self.labels[j] for j in cells if j in self.labels]
        if any(cells & box for box in self.pieces):
            self.note = "Boxes cannot overlap"
        elif len(clues) != 1:
            self.note = "Include exactly one clue"
        elif clues[0][0] != len(cells) or (
            clues[0][1] and clues[0][1] != p.shape(cells, self.n)
        ):
            self.note = "Check the area and shape"
        else:
            self.remember()
            self.pieces.append(cells)
            if sum(map(len, self.pieces)) == self.n**2:
                self.finish("won", "Covered")

    def merge(self, i):
        j = self.pick
        if not self.board[i]:
            self.note = "Empty space"
        elif j is None or i == j:
            self.pick = None if i == j else i
        elif i not in p.neighbors(j, self.n):
            self.note = "Choose a neighbour"
            self.pick = i
        elif self.board[i] != self.board[j] and -1 not in (
            self.board[i],
            self.board[j],
        ):
            self.note = "Numbers must match"
            self.pick = i
        else:
            self.remember()
            self.board[i] = 2 * max(self.board[i], self.board[j])
            self.board[j] = 0
            self.pick = None
            if sum(map(bool, self.board)) == 1:
                self.finish("won", f"Fused to {self.board[i]}")
            elif self.options["dead"] and not any(
                a and self.board[k] and (a == self.board[k] or -1 in (a, self.board[k]))
                for h, a in enumerate(self.board)
                for k in p.neighbors(h, self.n)
            ):
                self.note = "No merges left · undo or restart"

    def cycle_value(self, i, right=False):
        reverse = right ^ self.options["reverse"]
        return (self.board[i] + (-1 if reverse else 1)) % (
            self.n + 1 if self.kind == "sudoku" else 3
        )

    def begin_stroke(self, key):
        if self.kind == "trails":
            if key != " ":
                return False
            self.stroke = Stroke(key, 0)
            self.key(key)
            if not self.path:
                self.stroke = None
            return True
        if self.kind not in ("crowns", "binary", "sudoku"):
            return False
        if key == " ":
            value = (
                self.board[self.pos]
                if self.pos in getattr(self, "fixed", ())
                else self.cycle_value(self.pos)
            )
        elif key == "backspace":
            value = 0
        elif (
            len(key) == 1
            and key in "0123456789"
            and int(key) <= (self.n if self.kind == "sudoku" else 2)
        ):
            value = int(key)
        else:
            return False
        self.stroke = Stroke(key, value, value in self.pencil.get(self.pos, ()))
        self.note = ""
        self.paint(first=True)
        return True

    def paint(self, first=False):
        i = self.pos
        if self.kind == "trails":
            self.cell(i)
            if not self.path:
                self.stroke = None
            return
        if i in getattr(self, "fixed", ()):
            return
        value = self.stroke.value
        if not first and value and self.options["empty"] and self.board[i]:
            return
        # Preserve existing digits and never toggle the same note twice.
        if (
            value
            and self.options.get("notes")
            and (
                self.board[i]
                or (value in self.pencil.get(i, ())) != self.stroke.erase_note
            )
        ):
            return
        self.set_cell(i, value)

    def cell(self, i, right=False):
        self.pos = i
        if self.kind in ("binary", "sudoku", "crowns"):
            self.set_cell(i, self.cycle_value(i, right))
        elif right:
            self.key("backspace")
        elif self.kind in ("trails", "circuit"):
            self.trace(i)
            if self.kind == "circuit":
                self.pos = self.path[-1]
        elif self.kind == "patches":
            self.box(i)
        elif self.kind == "fusion":
            self.merge(i)

    def select_row(self, i, *, insert=False):
        if self.stage == "sort":
            self.pos = i
            if self.pick is None:
                self.pick = i
            else:
                self.remember()
                a, b = self.pick - 1, i - 1
                if insert:
                    self.order.insert(b, self.order.pop(a))
                else:
                    self.order[a], self.order[b] = self.order[b], self.order[a]
                self.pick = None
                if self.order in (self.middle, self.middle[::-1]):
                    self.stage = "ends"
                    self.pos = 0
                    self.history.clear()
        elif self.row_id(i) not in self.solved:
            self.pos = i
            self.entry = ""

    def row_id(self, i):
        reverse = self.n > 3 and self.order[0] == self.n - 2
        return (
            [self.n - 1] + self.order + [0]
            if reverse
            else [0] + self.order + [self.n - 1]
        )[i]

    @property
    def five_feedback(self):
        """Share tile colours for a completed win without sending guesses."""
        if self.kind != "five" or self.outcome != "won":
            return None
        return "".join(str(mark) for word in self.guesses for mark in p.feedback(self.answer, word))

    @property
    def reward(self):
        misses = sum(word != self.answer for word in self.guesses)
        return 100 - max(0, misses - 2) * 10

    def submit(self):
        word = self.entry.strip()
        if self.kind == "five":
            if len(word) != self.n or (word != self.answer and word not in p.dictionary(self.n)):
                self.note = (
                    f"Enter {self.n} letters" if len(word) != self.n else "Unknown word"
                )
                return
            if not self.options["repeat"] and word in self.guesses:
                self.note = "Already guessed"
                return
            if self.hard:
                for guess in self.guesses:
                    marks = p.feedback(self.answer, guess)
                    if any(m == 2 and word[i] != guess[i] for i, m in enumerate(marks)):
                        self.note = "Keep the green letters in place"
                        return
                    required = Counter(c for c, m in zip(guess, marks) if m)
                    if required - Counter(word):
                        self.note = "Reuse all revealed letters"
                        return
            self.guesses.append(word)
            if word == self.answer:
                self.finish("won", f"Solved · {self.reward} points")
            elif len(self.guesses) == self.attempts:
                self.finish("lost", f"Answer · {self.answer}")
        elif self.kind == "link":
            self.guesses.append(word or "—")
            if category_match(word, self.names):
                self.done = f"Linked · {self.names[0]}"
            elif len(self.guesses) == self.n:
                self.done = f"Answer · {self.names[0]}"
        else:
            idx = self.row_id(self.pos)
            if word != self.rungs[idx][0]:
                self.note = "Try again"
            else:
                self.solved.add(idx)
                if len(self.solved) == self.n:
                    self.done = "Complete"
                elif self.stage == "solve" and len(self.solved) == self.n - 2:
                    self.stage = "sort"
                    self.pos = 1
                else:
                    self.pos = next(
                        i
                        for i in self.active_rows()
                        if self.row_id(i) not in self.solved
                    )
        self.entry = ""

    def active_rows(self):
        return [0, self.n - 1] if self.stage == "ends" else self.middle

    def key(self, k):
        if self.done:
            return
        inspecting = (
            "\n" in self.note
            and not self.typing
            and self.kind not in ("circuit", "ladder")
            and self.stroke is None
            and VIM.get(k, k) in DIRS
        )
        if not inspecting:
            self.note = ""
        self.checked.clear()
        if k == "c" and self.kind in ("binary", "sudoku", "crowns"):
            self.validate(True)
            return
        if k == "m" and self.kind == "sudoku":
            self.options["notes"] = not self.options["notes"]
            return
        if self.kind == "ladder" and k in ("up", "down", "tab"):
            rows = [
                i
                for i in self.active_rows()
                if self.stage == "sort" or self.row_id(i) not in self.solved
            ]
            self.pos = rows[
                (rows.index(self.pos) + (-1 if k == "up" else 1)) % len(rows)
            ]
            self.entry = ""
        elif self.typing:
            if k == "backspace":
                self.entry = self.entry[:-1]
            elif k == "enter":
                self.submit()
            elif (
                len(k) == 1
                and (k.isascii() and k.isalpha() or self.kind == "link" and k == " ")
                and len(self.entry)
                < {"five": self.n, "ladder": 4, "link": 24}[self.kind]
            ):
                self.entry += k.upper()
        elif k in ("undo", "u"):
            self.undo()
        elif self.kind == "ladder":
            if k in ("enter", " "):
                self.select_row(self.pos)
            elif k == "backspace":
                self.pick = None
        elif VIM.get(k, k) in DIRS:
            dr, dc = DIRS[VIM.get(k, k)]
            r, c = divmod(self.pos, self.n)
            if 0 <= r + dr < self.n and 0 <= c + dc < self.n:
                self.pos += dr * self.n + dc
                if self.kind == "circuit":
                    self.cell(self.pos)
                elif self.stroke is not None:
                    self.paint()
        elif k in (" ", "enter"):
            self.cell(self.pos)
        elif k == "backspace":
            if self.kind in ("binary", "crowns", "sudoku"):
                self.set_cell(self.pos, 0)
            elif self.pick is not None:
                self.pick = None
            elif self.kind in ("circuit", "trails") and self.path:
                if len(self.path) > 1 or self.kind == "trails":
                    self.remember()
                    self.path.pop()
                    if self.path:
                        self.pos = self.path[-1]
            else:
                self.undo()
        elif (
            len(k) == 1
            and k in ("0123456789"[: self.n + 1] if self.kind == "sudoku" else "012")
            and self.kind in ("binary", "sudoku", "crowns")
        ):
            self.set_cell(self.pos, int(k))


def category_match(word, names):
    def normal(s):
        return re.sub(
            r"^(?:A |AN |THE |TYPES OF |KINDS OF )",
            "",
            re.sub("[^A-Z0-9]+", " ", s.upper()).strip(),
        )

    word = normal(word)
    for name in names:
        name = normal(name)
        if word == name or word == name + "S" or name == word + "S":
            return True
        if name.endswith("IES") and word == name[:-3] + "Y":
            return True
    return False
