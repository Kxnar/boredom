import json
import os
from pathlib import Path

from . import settings as prefs
from .games import DIRS, GAMES, VIM, Game
from .screen import LOGO, PALETTES, STYLES, SYMBOLS, Canvas

CONFIG = (
    Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    / "boredom"
    / "theme.json"
)
KINDS = prefs.PUBLIC
OPTIONS = (
    [("theme", name) for name in PALETTES]
    + [("symbol", name) for name in SYMBOLS]
    + [("style", name) for name in STYLES]
)


def fresh():
    return os.urandom(4).hex()


class App:
    hosted = False

    def __init__(
        self, seed, kind=None, *, shared=False, level=None, size=None, attempts=None
    ):
        self.config = (
            {kind: prefs.defaults(kind) for kind in KINDS}
            if self.hosted
            else prefs.preferences()
        )
        self.seed = seed.lower()
        if shared or "." in seed:
            self.seed, self.config = prefs.load_token(seed, self.config)
        if level:
            for k in [kind] if kind else KINDS:
                self.config[k]["difficulty"] = level
        if size is not None:
            self.config[kind]["size"] = size
        if attempts is not None:
            self.config["five"]["attempts"] = attempts
        self.back = None
        self.running = True
        self.caps_lock = False
        self.index = 0
        self.games = {}
        self.game = None
        self.modal = None
        self.message = ""
        self.drag = None
        self.theme = "Midnight"
        self.symbol = "Sky"
        self.style = "Pixel art"
        if not self.hosted:
            self.load_theme()
        if kind:
            self.open(kind)

    def load_theme(self):
        try:
            theme, symbol, *style = json.loads(CONFIG.read_text())
            if theme in PALETTES and symbol in SYMBOLS:
                self.theme, self.symbol = theme, symbol
            if style and style[0] in STYLES:
                self.style = style[0]
        except (OSError, ValueError, TypeError):
            pass

    def open(self, kind):
        self.modal = None
        self.index = KINDS.index(kind)
        if kind not in self.games:
            self.games[kind] = Game(kind, self.seed, self.config[kind])
        self.game = self.games[kind]

    @property
    def code(self):
        return prefs.token(self.seed, self.config)

    def change(self, seed, shared=False):
        old = self.code
        if shared:
            try:
                seed, self.config = prefs.load_token(seed, self.config)
            except ValueError as e:
                self.message = str(e)
                return
        if seed != self.seed or self.code != old:
            self.seed = seed
            self.games = {}
            if self.game:
                self.open(self.game.kind)
        self.modal = None

    def show(self, name):
        if self.game and "\n" in self.game.note:
            self.game.note = ""
        self.back = (
            "settings"
            if self.modal == "settings" and name in ("theme", "?", "reset")
            else None
        )
        if name == "settings":
            self.draft = self.game.options.copy()
            self.cursor = 0
        self.modal = name
        self.message = ""
        self.drag = None
        self.menu_index = list(PALETTES).index(self.theme)
        self.edit = ""

    @property
    def command(self):
        return (
            "boredom "
            + (self.game.kind + " " if self.game else "")
            + "--seed "
            + self.code
        )

    def draw(self, w, h, cell=None):
        opts = self.game.options if self.game and not self.modal else {}
        style = opts.get("style", "General")
        pieces = opts.get("pieces", "General")
        s = Canvas(
            w,
            h,
            self.theme,
            self.symbol if pieces == "General" else pieces,
            self.style if style == "General" else style,
            cell,
        )
        if w < 52 or h < 22:
            s.center(h // 2, "boredom · needs 52 × 22", "a")
            s.center(h // 2 + 1, "enlarge terminal or Ctrl-C to exit")
        elif self.modal:
            self.overlay(s)
        elif not self.game:
            self.home(s)
        else:
            self.play(s)
        return s

    def home(self, s):
        step = 2 if s.h >= 33 else 1
        y = s.cy - ((len(KINDS) - 1) * step + 5) // 2
        x = s.cx - 24
        for i, row in enumerate(LOGO):
            s.center(y + i, row, "a", bold=True)
        y += 5
        icons = [s.glyphs[0], s.glyphs[2], "└", "▥", "6", "×", "?"]
        for i, kind in enumerate(KINDS):
            name, tag, _ = GAMES[kind]
            active = i == self.index
            action = ("open", kind)
            bg = "k" if active else "b"
            row = y + i * step
            s.put(x, row, " " * 48, "m", bg, action=action)
            s.put(x + 1, row, str(i + 1), "a" if active else "d", bg, action=action)
            s.put(x + 4, row, icons[i], "a" if i < 6 else "g", bg, True, action)
            s.put(x + 7, row, name, "f" if active else "m", bg, True, action)
            s.put(x + 21, row, tag, "m" if active else "d", bg, action=action)
            state = ""
            if kind in self.games:
                done = self.games[kind].done
                state = "×" if done.startswith("Answer") else "✓" if done else "·"
            s.put(
                x + 46,
                row,
                state or ("›" if active else " "),
                "r" if state == "×" else "g" if state else "a",
                bg,
                action=action,
            )
        s.center(
            s.h - 4,
            "seed  "
            + self.code
            + " · "
            + self.theme
            + "  "
            + s.glyphs[0]
            + " "
            + s.glyphs[1],
            "m",
            action="#",
        )
        s.bar(
            s.h - 2,
            [
                ("↵", "play", "enter"),
                ("n", "new", "n"),
                ("s", "seed", "#"),
                ("t", "theme", "theme"),
                ("?", "help", "?"),
                ("q", "quit", "q"),
            ],
        )

    def play(self, s):
        g = self.game
        if g.kind == "five":
            s.five(g)
        elif g.kind in ("link", "ladder"):
            s.words(g)
        else:
            s.grid(g)
        label = GAMES[g.kind][0]
        time = (
            f"  {int(g.elapsed) // 60:02d}:{int(g.elapsed) % 60:02d}"
            if g.options["timer"]
            else ""
        )
        if g.hard:
            label += " · Hard"
        label += time
        if g.done:
            if self.hosted:
                self.finished_panel(s)
                return
            s.center(
                s.h - 4,
                g.done + time,
                "g" if not g.done.startswith("Answer") else "a",
                bold=True,
            )
            s.bar(
                s.h - 2,
                [
                    ("`", "settings", "`"),
                    ("n", "new", "n"),
                    ("r", "replay", "reset"),
                    ("#", "share", "#"),
                    ("Esc", "home", "esc"),
                ],
            )
            return
        if "\n" in g.note:
            observation, question = g.note.split("\n", 1)
            # Keep the entire board visible at minimum terminal height.
            bottom = s.h - 1 if g.kind == "binary" and s.h <= 2 * g.n + 3 else s.h - 2
            s.center(bottom - 2, observation, "a", bold=True)
            s.center(bottom - 1, question, "f")
        else:
            bottom = s.h - 2
            self.status(s, g, label, time)
        if g.typing and self.caps_lock:
            s.center(s.h - 1, " WARNING: CAPS LOCK IS ON ", "ink", "a", bold=True)
        if not g.options["controls"]:
            s.center(bottom, "`  settings", "d", action="`")
            return
        items = [
            ("P" if g.typing else "p", "style", "style"),
            ("?", "rules", "?"),
            ("`", "settings", "`"),
            ("Esc", "home", "esc"),
        ]
        if s.w >= 68:
            items.insert(
                0, ("Enter", "guess", "enter") if g.typing else ("u", "undo", "u")
            )
            if not self.hosted:
                items.insert(1, ("#", "seed", "#"))
        if s.w >= 82 and not g.typing:
            items.insert(0, ("Space", "pick", " "))
        if g.kind in ("binary", "sudoku", "crowns"):
            items.insert(0, ("c", "check", "c"))
        if not self.hosted or not self.ranked:
            items.insert(0, ("I" if g.typing else "i", "hint", "hint"))
        # Keep labels on narrow windows by dropping secondary actions first.
        for key in ("Space", "#", "c", "u", "Enter"):
            if sum(len(k) + len(t) + 4 for k, t, _ in items) - 3 > s.w:
                items = [x for x in items if x[0] != key]
        s.bar(bottom, items)

    def status(self, s, g, label, time):
        if (
            g.kind == "binary"
            and g.note == "Pixel art"
            and (
                s.h < g.n * 4 + 6
                or s.w < g.n * 10 - 1
                or g.options["scale"] == "Compact"
            )
        ):
            s.center(s.h - 4, "Compact board · using text", "a")
        elif g.note:
            if g.kind == "binary" and s.h <= g.n * 2 + 3:
                s.center(s.h - 1, g.note, "a")
            else:
                s.center(s.h - 4, g.note, "a")
        if g.kind == "link" and g.guesses and not g.note:
            s.center(s.h - 4, f"Last guess   ·   {g.guesses[-1]}", "d")
        if g.kind == "five":
            from datetime import date

            mode = (
                "Hard"
                if g.hard
                else "daily"
                if self.seed == date.today().isoformat()
                else "seed"
            )
            status = [
                (mode, self.code, "#"),
                ("guess", f"{len(g.guesses)}/{g.attempts}", "?"),
                ("time", time.strip(), "`") if time else ("reward", str(g.reward), "?"),
            ]
            if len(self.code) + 33 > s.w:
                status.pop()
            x = (
                s.cx
                - (sum(len(a + b) + 1 for a, b, _ in status) + 3 * (len(status) - 1))
                // 2
            )
            for j, (a, b, act) in enumerate(status):
                s.put(x, s.h - 3, a + " ", action=act)
                x += len(a) + 1
                s.put(x, s.h - 3, b, ["a", "g", "f"][j], bold=True, action=act)
                x += len(b)
                if j + 1 < len(status):
                    s.put(x, s.h - 3, " · ", "a")
                    x += 3
        else:
            status = label + "   ·   " + self.code
            s.center(
                s.h - 3,
                status if len(status) <= s.w else self.code + time,
                "m",
                action="#",
            )

    def overlay(self, s):
        y = s.cy - 7
        if self.modal == "settings":
            self.settings_panel(s)
        elif self.modal == "exit":
            s.center(s.cy - 2, "Leave boredom?", "a", bold=True)
            if self.games:
                s.center(s.cy, "This session's progress will be lost.", "m")
            s.bar(s.cy + 2, [("Enter", "quit", "enter"), ("Esc", "stay", "esc")])
        elif self.modal == "apply":
            s.center(s.cy - 1, "Replace this board with the new settings?", "a")
            s.bar(s.cy + 2, [("Enter", "replace", "enter"), ("Esc", "back", "esc")])
        elif self.modal == "theme":
            preview = bool(s.cell and s.h >= 30 and s.w >= 59)
            y = s.cy - 9 - int(preview)
            x = s.cx - 17
            s.center(y, "choose a palette", "a", bold=True)
            s.center(y + 7, "choose pieces", "a", bold=True)
            s.center(y + 13, "General style", "a", bold=True)
            for i, (key, name) in enumerate(OPTIONS):
                bg = "k" if self.menu_index == i else "b"
                act = ("theme", i)
                row = (
                    y + 1 + i
                    if key == "theme"
                    else y + 8 + i - len(PALETTES)
                    if key == "symbol"
                    else y + 14 + int(preview) + (3 + int(preview)) * STYLES.index(name)
                )
                tick = "✓ " if getattr(self, key) == name else "  "
                if name == "Pixel art" or (preview and name == "Text"):
                    for offset in (-1, 1):
                        s.put(x, row + offset, " " * 34, "m", bg, action=act)
                s.put(x, row, tick + name.ljust(32), "f", bg, True, act)
                if key == "theme":
                    for j, c in enumerate(PALETTES[name].split()[3:7]):
                        s.put(x + 19 + j * 3, row, "   ", "ink", c, action=act)
                elif key == "symbol":
                    s.put(x + 19, row, "    ".join(SYMBOLS[name]), "f", bg, True, act)
                else:
                    for v, fg in ((1, "a"), (2, "9fb7fe")):
                        cx = x + 20 + (v - 1) * 9
                        if preview and name == "Text":
                            s.label_image(cx, row, 3, 1, s.glyphs[v - 1], fg, bg)
                        else:
                            s.binary_piece(cx, row, v, fg, bg, act, name)
            if s.h >= 26 and (s.h < 30 or s.w < 59):
                s.center(s.h - 4, "Pixel art needs 59 × 30 for the board", "d")
            s.bar(
                s.h - 2,
                [
                    ("↑↓", "select", "down"),
                    ("Enter", "apply", "enter"),
                    ("Esc", "back", "esc"),
                ],
            )
        elif self.modal == "seed":
            s.center(
                y,
                "share this set" if not self.game else "share this puzzle",
                "a",
                bold=True,
            )
            s.center(
                y + 2,
                self.command if len(self.command) <= s.w else self.code,
                "f",
                "t",
                action="copy",
            )
            s.center(y + 3, "[ Ctrl-S  copy command ]", "a", action="copy")
            s.center(y + 5, "enter another seed", "m")
            s.center(y + 6, (self.edit + "▏").center(36), "f", "k")
            for i, c in enumerate("1234567890"):
                s.tile(s.cx - 19 + i * 4, y + 8, c, -1, "k", c)
            s.keyboard(y + 9, step=1)
            s.bar(
                y + 13,
                [
                    ("-", "", "-"),
                    (".", "", "."),
                    ("_", "", "_"),
                    ("daily", "", "daily"),
                    ("random", "", "new"),
                ],
            )
            s.bar(s.h - 2, [("Enter", "load", "enter"), ("Esc", "back", "esc")])
        elif self.modal in ("reset", "new"):
            s.center(
                s.cy - 1,
                "Restart this puzzle?"
                if self.modal == "reset"
                else "Replace the set with a fresh seed?",
                "a",
            )
            s.bar(s.cy + 2, [("Enter", "yes", "enter"), ("Esc", "back", "esc")])
        elif self.modal == "?":
            g = self.game
            s.center(
                y,
                GAMES[g.kind][0] if g else "boredom   /   quick guide",
                "a",
                bold=True,
            )
            lines = (
                GAMES[g.kind][2].split("|")
                if g
                else [
                    f"Choose 1–{len(KINDS)}, use ↑ ↓ and Enter, or click.",
                    "Share a seed with #. It includes board settings.",
                    "Esc or q goes home. ` opens settings.",
                    "Progress lasts until you quit or change seed.",
                    "Themes and pieces are saved on this device.",
                ]
            )
            if g and g.options.get("hold"):
                lines.append(
                    "Hold Space and move to trace letters."
                    if g.kind == "trails"
                    else "Hold Space or a digit and move to paint."
                )
            for j, line in enumerate(lines):
                s.center(y + 2 + j, line, "f")
            for j, line in enumerate(
                [
                    "↑ ↓ ← → / hjkl   move   ·   Space   select"
                    if g and not g.typing
                    else "Type lowercase   ·   I hint   P style   Q home"
                    if g
                    else "Click keys or type directly",
                    "`  settings   ·   Ctrl-T  theme   ·   #  share"
                    if g and g.typing
                    else "p  style   ·   Ctrl-T  theme   ·   #  share",
                    "Ctrl-N   new set   ·   Ctrl-R   restart"
                    if g
                    else "n   new set   ·   d   daily set",
                    "Backspace   clear   ·   Ctrl-Z   undo"
                    if g and not g.typing
                    else "Esc   back   ·   Ctrl-C   quit",
                ]
            ):
                s.center(y + 10 + j, line, "m")
            items = [("t", "theme", "theme"), ("#", "seed", "#")]
            if g:
                items.append(("r", "reset", "reset"))
                if not g.done:
                    items.append(("I" if g.typing else "i", "hint", "hint"))
            s.bar(s.h - 2, items + [("Esc", "back", "esc")])
        if self.message:
            s.center(s.h - 4, self.message, "g")

    def copy(self):
        if os.getenv("WAYLAND_DISPLAY"):
            import shutil
            import subprocess

            if shutil.which("wl-copy"):
                try:
                    subprocess.run(
                        ["wl-copy", self.command],
                        check=True,
                        timeout=2,
                        stderr=subprocess.DEVNULL,
                    )
                    self.message = "Copied"
                    return
                except (OSError, subprocess.SubprocessError):
                    pass
        self.message = "Hold Shift and select the command to copy"

    def hint(self):
        from .hints import suggest

        g = self.game
        g.note = "\n".join(suggest(g))
        self.modal = None

    def save_theme(self):
        try:
            CONFIG.parent.mkdir(parents=True, exist_ok=True)
            CONFIG.write_text(json.dumps([self.theme, self.symbol, self.style]))
        except OSError:
            if self.modal:
                self.message = "Theme applied for this session only"
            elif self.game:
                self.game.note = "Style applied for this session only"

    def overlay_key(self, k):
        if self.modal == "settings":
            self.settings_key(k)
            return
        if self.modal == "exit":
            if k in ("enter", "y"):
                self.running = False
            elif k in ("esc", "q", "n"):
                self.modal = None
            return
        if self.modal == "apply":
            if k in ("enter", "y"):
                self.apply_settings(True)
            elif k in ("esc", "q", "n"):
                self.modal = "settings"
            return
        if k == "esc" or (k == "q" and self.modal != "seed"):
            self.modal, self.back = self.back, None
        elif self.modal == "theme":
            if k in ("up", "down", "j", "k", "tab"):
                self.menu_index = (
                    self.menu_index + (-1 if k in ("up", "k") else 1)
                ) % len(OPTIONS)
            elif k in ("enter", " ") or isinstance(k, tuple):
                if isinstance(k, tuple):
                    self.menu_index = k[1]
                key, name = OPTIONS[self.menu_index]
                setattr(self, key, name)
                if key == "style" and self.game and self.game.kind == "binary":
                    self.game.note = self.style
                self.save_theme()
        elif self.modal == "seed":
            self.message = ""
            if k in ("copy", "#"):
                self.copy()
            elif k == "enter" and self.edit:
                self.change(self.edit, shared=True)
            elif k == "daily":
                from datetime import date

                self.change(date.today().isoformat())
            elif k == "new":
                self.change(fresh())
            elif k == "backspace":
                self.edit = self.edit[:-1]
            elif (
                len(k) == 1
                and k.isascii()
                and (k.isalnum() or k in "-_.")
                and len(self.edit) < 34
            ):
                self.edit += k.lower()
        elif self.modal == "?":
            if k in ("t", "theme", "#"):
                self.show("seed" if k == "#" else "theme")
            elif self.game and k in ("reset", "r"):
                self.show("reset")
            elif self.game and not self.game.done and k in ("i", "I", "hint"):
                self.hint()
            elif k in ("?", "!", "enter"):
                self.modal = None
        elif k in ("y", "enter"):
            if self.modal == "reset":
                self.game = Game(self.game.kind, self.seed, self.config[self.game.kind])
                self.games[self.game.kind] = self.game
                self.modal = None
            else:
                self.change(fresh())
        elif k == "n":
            self.modal = None

    def keyboard(self, k, phase):
        """Only release-aware keys can start a stroke. Raw keys stay taps."""
        g = self.game
        if phase == 3:
            if g and g.stroke and k in ("blur", g.stroke.key):
                g.stroke = None
            return False
        moving = VIM.get(k, k) in DIRS
        circuit_undo = (
            g and g.kind == "circuit" and not g.done and not self.modal
            and k in ("u", "undo")
        )
        if phase == 2 and not moving and k != "backspace" and not circuit_undo:
            return False
        if g and not g.done and not self.modal:
            if phase == 2 and g.stroke and k == g.stroke.key:
                return False
            if phase == 1 and g.options.get("hold") and g.begin_stroke(k):
                return True
        self.key(k)
        return True

    def key(self, k):
        g = self.game
        if g:
            if g.stroke and not self.modal and VIM.get(k, k) in DIRS:
                g.key(k)
                return
            g.stroke = None
        if g and g.typing and not g.done and not self.modal:
            if k in ("i", "p", "q"):
                g.key(k)
                return
            if k in ("I", "P", "Q"):
                k = k.lower()
        if k == "quit":
            self.running = False
        elif self.modal:
            self.overlay_key(k)
        elif k in ("esc", "q"):
            if g:
                self.game = None
            else:
                self.show("exit")
        elif k == "`" and g:
            self.show("settings")
        elif k in ("?", "!", "theme", "#", "new"):
            self.show({"!": "?", "#": "seed"}.get(k, k))
        elif not g:
            if isinstance(k, tuple):
                self.open(k[1])
            elif k in ("up", "k", "down", "j", "tab"):
                self.index = (self.index + (-1 if k in ("up", "k") else 1)) % len(KINDS)
            elif k in ("enter", " "):
                self.open(KINDS[self.index])
            elif k in ("s", "t"):
                self.show("seed" if k == "s" else "theme")
            elif k in ("n", "d"):
                if k == "n" and self.games:
                    self.show("new")
                elif k == "n":
                    self.change(fresh())
                else:
                    from datetime import date

                    self.change(date.today().isoformat())
            elif len(k) == 1 and k in "123456789"[:len(KINDS)]:
                self.open(KINDS[int(k) - 1])
        elif k in ("i", "hint") and not g.done:
            self.hint()
        elif k in ("p", "style"):
            if g.options["style"] == "General":
                self.style = STYLES[1 - STYLES.index(self.style)]
                g.note = self.style
                self.save_theme()
            else:
                style = STYLES[1 - STYLES.index(g.options["style"])]
                g.note = g.options["style"] = self.config[g.kind]["style"] = style
                if not self.hosted:
                    try:
                        prefs.save(g.kind, self.config[g.kind])
                    except OSError:
                        g.note = "Style applied for this session only"
        elif k == "reset" or g.done and k == "r":
            self.show("reset")
        elif g.done:
            if k in ("n", "enter"):
                self.change(fresh())
        elif not g.typing and k in ("t", "s", "n", "r"):
            self.show({"s": "seed", "t": "theme", "n": "new", "r": "reset"}[k])
        elif isinstance(k, tuple):
            g.select_row(k[1])
        else:
            g.key(k)

    def mouse(self, action, button, release):
        g = self.game
        if g and not release:
            g.stroke = None
        if release:
            if (
                self.drag is not None
                and isinstance(action, int)
                and action != self.drag
                and g
                and not g.done
                and g.kind in ("fusion", "patches")
                and g.pick is not None
            ):
                g.cell(action)
            self.drag = None
            return
        if button in (64, 65) and (not g or self.modal in ("theme", "settings")):
            self.key("up" if button == 64 else "down")
        elif button == 32:
            if (
                self.drag is not None
                and isinstance(action, int)
                and g
                and not g.done
                and action != g.pos
            ):
                if (
                    g.options.get("paint")
                    and self.drag not in getattr(g, "fixed", ())
                    and not g.options.get("notes")
                ):
                    g.pos = action
                    if not g.options["empty"] or not g.board[action]:
                        g.set_cell(action, g.board[self.drag])
                elif g.kind in ("trails", "circuit"):
                    g.note = ""
                    g.cell(action)
                elif g.kind in ("patches", "fusion"):
                    g.pos = action
        elif button in (0, 2) and action is not None:
            self.drag = None
            if isinstance(action, int):
                if g and not g.done:
                    g.note = ""
                    g.cell(action, button == 2)
                    if button == 0:
                        if (
                            g.kind == "patches"
                            and g.pick == action
                            and action in g.labels
                            and g.labels[action][0] == 1
                        ):
                            g.box(action)
                        self.drag = action
            else:
                self.key(action)

    def settings_fields(self):
        return prefs.fields(self.game.kind)

    def settings_panel(self, s):
        kind = self.game.kind
        rows = self.settings_fields()
        count = min(len(rows), s.h - 10)
        first = max(0, min(len(rows) - count, self.cursor - count // 2))
        x = s.cx - 24
        y = (s.h - count - 9) // 2
        s.center(y, GAMES[kind][0] + "   /   Settings", "a", bold=True)
        help_text = "Daily puzzle settings are fixed." if self.hosted else prefs.RULE_HELP[kind]
        s.center(y + 1, help_text, "m")
        if first:
            s.center(y + 2, "↑ more", "d", action="up")
        for i in range(first, first + count):
            key, title, _choices = rows[i]
            v = self.draft[key]
            value = ("On" if v else "Off") if type(v) is bool else str(v)
            if title == "Board size":
                value = f"{v} × {v}"
            mark = "*" if self.draft[key] != self.game.options[key] else " "
            bg = "k" if i == self.cursor else "b"
            line = y + 3 + i - first
            act = ("setting", i, 1)
            s.put(
                x,
                line,
                mark + " " + title.ljust(30),
                "f" if i == self.cursor else "m",
                bg,
                True,
                act,
            )
            s.put(x + 32, line, " ‹ ", "a", bg, True, ("setting", i, -1))
            s.put(
                x + 35,
                line,
                value.center(10),
                "g" if v is True else "d" if v is False else "f",
                bg,
                True,
                act,
            )
            s.put(x + 45, line, " › ", "a", bg, True, act)
        last = y + 3 + count
        if first + count < len(rows):
            s.center(last, "↓ more", "d", action="down")
        s.bar(
            last + 1,
            [
                ("t", "theme", "t"),
                ("?", "rules", "?"),
                *([] if self.hosted else [("r", "restart", "r")]),
                ("x", "defaults", "x"),
            ],
        )
        s.bar(
            last + 3,
            [("`", "apply & play", "`"), ("Esc", "home", "esc"), ("d", "discard", "d")],
        )
        s.center(last + 4, "↑↓ select   ·   ←→ change   ·   click to cycle", "d")

    def settings_key(self, k):
        fields = self.settings_fields()
        if k in ("esc", "q", "a", "`"):
            self.to_home = k in ("q", "esc")
            self.apply_settings(False)
        elif k == "d":
            self.modal = None
        elif k in ("up", "k", "down", "j", "tab"):
            self.cursor = (self.cursor + (-1 if k in ("up", "k") else 1)) % len(fields)
        elif k in ("t", "theme", "?", "r"):
            self.show({"t": "theme", "r": "reset"}.get(k, k))
        elif k == "x":
            self.draft = prefs.defaults(self.game.kind)
        elif isinstance(k, tuple) or k in ("left", "right", "h", "l", "enter", " "):
            if isinstance(k, tuple):
                _, self.cursor, delta = k
            else:
                delta = -1 if k in ("left", "h") else 1
            key, _, choices = fields[self.cursor]
            self.draft[key] = choices[
                (choices.index(self.draft[key]) + delta) % len(choices)
            ]

    def apply_settings(self, confirmed):
        g = self.game
        changed = any(g.options.get(k) != self.draft.get(k) for k in prefs.PUZZLE)
        if (
            changed
            and not confirmed
            and (
                g.history
                or g.guesses
                or g.entry
                or g.done
                or getattr(g, "solved", None)
            )
        ):
            self.modal = "apply"
            return
        self.modal = None
        if self.draft != self.config[g.kind] or self.draft != g.options:
            self.config[g.kind] = self.draft.copy()
            if changed:
                self.games.pop(g.kind)
                self.open(g.kind)
            else:
                g.options.update(self.draft)
                g.checked.clear()
                g.note = ""
                g.validate()
            if not self.hosted:
                try:
                    prefs.save(g.kind, self.draft)
                except OSError:
                    self.game.note = "Settings applied for this session only"
        if self.to_home:
            self.game = None
