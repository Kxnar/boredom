"""SSH-only date picker and unranked play, isolated from the daily session."""

from .app import App
from .games import GAMES


class ArchiveApp(App):
    selected_day = None

    def home(self, s):
        super().home(s)
        s.center(s.h - 5, "a  archive", "a", action="a")

    def key(self, k):
        if k == "quit":
            self.running = False
        elif self.modal == "archive":
            self.archive_key(k)
        elif getattr(self.game, "is_remix", False):
            g = self.game
            shortcuts = not g.typing or g.done
            if k in ("esc", "Q") or k == "q" and shortcuts or g.done and k == "enter":
                self.game = self.drag = None
                self.modal = "archive"
            elif k == "reset" or k == "r" and shortcuts:
                from .remix import Remix

                self.rules = False
                self.game = Remix(g.kind, g.day, self.puzzle)
                self.drag = None
            elif k == "?":
                self.rules = not self.rules
            elif self.rules:
                self.rules = False
            elif not g.done:
                if k == "undo" and not g.typing:
                    g.undo()
                elif k == "hint" and not g.typing:
                    self.hint()
                else:
                    g.key(k)
        elif not self.modal and not self.game and k == "a":
            from . import archive

            self.dates = archive.calendar_days()
            self.dates.pop(archive.today().isoformat(), None)
            if self.dates and self.selected_day not in self.dates:
                self.selected_day = max(self.dates)
            self.picking = False
            self.show("archive")
        else:
            super().key(k)

    def choices(self):
        from . import archive

        return [
            kind for kind in archive.TITLES if kind in self.dates[self.selected_day]
        ]

    def archive_key(self, k):
        if k in ("esc", "q"):
            if self.picking:
                self.picking = False
            else:
                self.modal = None
        elif not self.dates:
            return
        elif self.picking:
            kinds = self.choices()
            if k in ("up", "down", "j", "k", "tab"):
                self.pick_index = (
                    self.pick_index + (-1 if k in ("up", "k") else 1)
                ) % len(kinds)
                return
            if isinstance(k, tuple) and k[0] == "puzzle":
                self.pick_index = k[1]
            elif isinstance(k, str) and len(k) == 1 and k in "123456789"[: len(kinds)]:
                self.pick_index = int(k) - 1
            elif k not in ("enter", " "):
                return
            try:
                from . import archive
                from .remix import Remix

                kind = kinds[self.pick_index]
                self.puzzle = archive.lookup(self.selected_day, kind)
                if self.puzzle is None:
                    raise ValueError("Missing puzzle")
                self.game = Remix(kind, self.selected_day, self.puzzle)
                self.rules = False
                self.modal = None
            except ValueError:
                self.message = "Puzzle unavailable"
        elif k in ("enter", " ") or isinstance(k, tuple) and k[0] == "day":
            if isinstance(k, tuple):
                self.selected_day = k[1]
            self.pick_index = 0
            self.picking = True
        else:
            delta = {
                "left": -1,
                "h": -1,
                "right": 1,
                "l": 1,
                "up": -7,
                "k": -7,
                "down": 7,
                "j": 7,
            }.get(k)
            if delta:
                from datetime import date, timedelta

                target = date.fromisoformat(self.selected_day) + timedelta(days=delta)
                self.selected_day = min(
                    self.dates, key=lambda d: abs((date.fromisoformat(d) - target).days)
                )
            elif k in ("[", "]", "{", "}"):
                months = sorted({d[:7] for d in self.dates})
                index = (
                    months.index(self.selected_day[:7])
                    + {"[": -1, "]": 1, "{": -12, "}": 12}[k]
                )
                month = months[max(0, min(len(months) - 1, index))]
                self.selected_day = max(d for d in self.dates if d.startswith(month))

    def overlay(self, s):
        if self.modal != "archive":
            return super().overlay(s)
        y = (s.h - 20) // 2
        s.center(y, "Puzzle archive   /   Unranked", "a", bold=True)
        s.center(y + 1, "Archived puzzles · Pacific dates", "m")
        if not self.dates:
            s.center(s.cy, "No past puzzles stored yet.", "m")
            s.bar(y + 19, [("Esc", "home", "esc")])
            return
        from datetime import date

        day = date.fromisoformat(self.selected_day)
        if self.picking:
            from . import archive

            s.center(y + 3, day.strftime("%A, %d %B %Y"), "f", bold=True)
            for i, kind in enumerate(self.choices()):
                label = {
                    "trails": "Word Trails",
                    "link": "Hidden phrase",
                    "ladder": "Word ladder",
                }.get(kind, GAMES[kind][0])
                s.center(
                    y + 5 + i,
                    f" {i + 1}   {archive.TITLES[kind]:<16} {label:<16}",
                    "a" if self.pick_index == i else "f",
                    "k" if self.pick_index == i else "b",
                    action=("puzzle", i),
                )
            s.center(y + 16, self.message, "r")
            s.bar(y + 19, [("Enter", "play", "enter"), ("Esc", "calendar", "esc")])
            return
        import calendar

        s.center(y + 3, day.strftime("%B %Y"), "f", bold=True)
        s.center(y + 5, " Mo   Tu   We   Th   Fr   Sa   Su ", "m")
        for row, week in enumerate(calendar.monthcalendar(day.year, day.month)):
            for col, number in enumerate(week):
                if not number:
                    continue
                stamp = day.replace(day=number).isoformat()
                active = stamp == self.selected_day
                valid = stamp in self.dates
                s.put(
                    s.cx - 17 + col * 5,
                    y + 6 + row,
                    f"{number:3} ",
                    "a" if active else "f" if valid else "d",
                    "k" if active else "b",
                    active,
                    ("day", stamp) if valid else None,
                )
        s.center(y + 13, f"{self.selected_day}   ·   {len(self.choices())} games", "g")
        s.bar(
            y + 15,
            [
                ("{", "− year", "{"),
                ("[", "− month", "["),
                ("]", "+ month", "]"),
                ("}", "+ year", "}"),
            ],
        )
        s.center(y + 17, "Arrow keys or click a date", "m")
        s.bar(y + 19, [("Enter", "games", "enter"), ("Esc", "home", "esc")])

    def play(self, s):
        g = self.game
        if not getattr(g, "is_remix", False):
            return super().play(s)
        from . import archive
        from .remix import WORDS

        if self.rules:
            rules = "Trace the hidden words with arrows and Space.|Move horizontally or vertically. Skip blank cells.|Undo to trim a path or recover a word."
            lines = (
                rules if g.kind == "trails" else WORDS.get(g.kind, GAMES[g.kind][2])
            ).split("|")
            for i, line in enumerate(lines):
                s.center(s.cy - 4 + i, line, "f")
            s.bar(s.h - 2, [("?", "back", "?")])
            return
        if g.typing:
            from textwrap import wrap

            s.center(1, WORDS[g.kind], "a")
            lines = [line for row in g.prompt() for line in wrap(row, s.w - 4)]
            for i, line in enumerate(lines):
                s.center(3 + i, line, "f", bold=True)
            if not g.done:
                s.center(s.h - 6, g.entry[-(s.w - 3) :] + "▏", "a")
        elif (g.kind != "crowns" and s.h < g.n * 2 + 3) or s.w < g.n * 4:
            s.center(s.cy, f"Enlarge to {max(52, g.n * 4)} × {g.n * 2 + 3}", "a")
        else:
            s.grid(g)
        s.center(s.h - 4, g.done or g.note, "g" if g.outcome == "won" else "a")
        label = "Archive"
        elapsed = int(g.elapsed)
        s.center(
            s.h - 3,
            f"{archive.TITLES[g.kind]} · {label} · {g.day} · {elapsed // 60:02}:{elapsed % 60:02}",
            "m",
        )
        items = [
            ("?", "rules", "?"),
            ("Ctrl-R", "retry", "reset"),
            ("Esc", "games", "esc"),
        ]
        if not g.typing:
            items.insert(0, ("u", "undo", "undo"))
        else:
            items.insert(0, ("↵", "guess", "enter"))
        s.bar(s.h - 2, items)
