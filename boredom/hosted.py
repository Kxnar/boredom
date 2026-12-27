"""Daily SSH play. Only the parent process reserves and scores attempts."""

import time
from dataclasses import dataclass

from . import settings as prefs
from .app import KINDS, fresh
from .games import GAMES, Game
from .history_ui import ArchiveApp
from .screen import LOGO

CATEGORIES = ("overall", *KINDS)


def duration(ms):
    if ms is None:
        return "—"
    seconds = int(ms) // 1000
    return f"{seconds // 60:02d}:{seconds % 60:02d}"


@dataclass
class Attempt:
    attempt_id: str
    started_at_ms: int
    saved: bool | None = None
    elapsed_ms: int | None = None

    def elapsed(self):
        return max(0, (time.time_ns() // 1_000_000 - self.started_at_ms) / 1000)


class HostedApp(ArchiveApp):
    hosted = True
    command = ""

    def __init__(self, send):
        super().__init__("")
        self.send = send
        self.day = ""
        self.snapshot = None
        self.attempts = {}
        self.practice = {}
        self.practice_only = set()
        self.pending = None
        self.category = 0
        self.modal = "connecting"

    @property
    def code(self):
        return self.day

    @property
    def locked(self):
        return self.modal in ("connecting", "starting", "authorizing")

    @property
    def ranked(self):
        return self.game is not None and self.games.get(self.game.kind) is self.game

    def open(self, kind):
        self.index = KINDS.index(kind)
        self.drag = self.modal = None
        if kind in self.games:
            self.game = self.games[kind]
            self.tick()
        elif kind in self.practice_only:
            self.open_practice(kind)
        else:
            self.game = None
            self.modal = "starting"

    def after_draw(self):
        # Flush the waiting screen before synchronous puzzle generation. Keep
        # this board out of the renderer and all input paths until authorized.
        if self.modal == "starting":
            kind = KINDS[self.index]
            if self.pending is None:
                self.pending = Game(kind, self.seed, self.config[kind])
            self.modal = "authorizing"
            self.send({"type": "ready", "game": kind})

    def open_practice(self, kind, new=False):
        if new or kind not in self.practice:
            game = Game(kind, fresh(), self.config[kind])
            # Changing the seed alone can still produce the same puzzle,
            # especially for Five's finite word list.
            if self.pending:
                field = "answer" if kind == "five" else "solution"
                while getattr(game, field) == getattr(self.pending, field):
                    game = Game(kind, fresh(), self.config[kind])
            self.practice[kind] = game
        self.game = self.practice[kind]
        self.pending = self.modal = self.drag = None

    def receive(self, msg):
        event = msg["type"]
        if event == "init" and self.modal == "connecting":
            from datetime import date

            self.day = date.fromisoformat(msg["day"]).isoformat()
            self.snapshot = msg.get("snapshot")
            if not prefs.BASE.fullmatch(msg["seed"]):
                raise ValueError("Expected a bare daily seed")
            self.seed, self.config = prefs.load_token(msg["seed"], self.config)
            for opts in self.config.values():
                opts["timer"] = True
            self.modal = None
        elif event == "start" and self.modal == "authorizing":
            kind = self.pending.kind
            if msg["game"] != kind:
                return
            if msg["mode"] == "practice":
                self.practice_only.add(kind)
                self.open_practice(kind, new=True)
                # Never display arbitrary server diagnostics on a player's PTY.
                if not self.snapshot:
                    self.game.note = "Rankings unavailable · practice only"
                elif kind in self.snapshot.get("attempts", {}):
                    self.game.note = "Daily attempt already used · practice only"
                else:
                    self.game.note = "Ranked attempt unavailable · practice only"
            elif (
                msg["mode"] == "ranked"
                and self.snapshot is not None
                and msg.get("attempt_id")
                and msg.get("started_at_ms")
            ):
                self.attempts[kind] = Attempt(msg["attempt_id"], msg["started_at_ms"])
                self.games[kind] = self.game = self.pending
                self.game.on_finish = self.finish
                self.pending = self.modal = None
                self.tick()
            else:
                self.modal = "failed"
        elif event == "result":
            kind = msg["game"]
            attempt = self.attempts.get(kind)
            if (
                not attempt
                or attempt.attempt_id != msg["attempt_id"]
                or attempt.saved is not None
                or not self.games[kind].outcome
            ):
                return
            attempt.saved = msg["saved"]
            attempt.elapsed_ms = msg.get("elapsed_ms")
            if attempt.elapsed_ms is not None:
                self.games[kind].elapsed = attempt.elapsed_ms / 1000
            if msg.get("snapshot") is not None:
                self.snapshot = msg["snapshot"]

    def tick(self):
        if self.ranked and not self.game.done:
            before = int(self.game.elapsed)
            self.game.elapsed = self.attempts[self.game.kind].elapsed()
            return self.game.options["timer"] and before != int(self.game.elapsed)
        return False

    def finish(self, game):
        attempt = self.attempts[game.kind]
        game.elapsed = attempt.elapsed()
        self.send(
            {
                "type": "finish",
                "game": game.kind,
                "attempt_id": attempt.attempt_id,
                "status": game.outcome,
                "guesses": len(game.guesses) if game.kind == "five" else None,
                "feedback": game.five_feedback,
            }
        )

    def save_theme(self):
        # Preferences belong only to this SSH session.
        pass

    def change(self, seed, shared=False):
        # Offline shortcuts must never replace the session seed or games.
        return

    def settings_fields(self):
        return [row for row in super().settings_fields() if row[0] not in prefs.PUZZLE]

    def show(self, name):
        if name not in ("seed", "new", "reset", "apply"):
            super().show(name)

    def hint(self):
        if not self.ranked:
            super().hint()

    def key(self, k):
        if k == "quit":
            self.running = False
        elif self.locked or k in ("#", "copy"):
            return
        elif self.modal == "archive" or getattr(self.game, "is_remix", False):
            super().key(k)
        elif self.modal == "failed":
            if k in ("enter", "r"):
                self.modal = "starting"
            elif k == "p":
                self.open_practice(self.pending.kind, new=True)
            elif k in ("esc", "q"):
                self.pending = self.modal = None
        elif self.modal in ("ranks", "stats"):
            if k in ("esc", "q"):
                self.modal = None
            elif self.modal == "ranks" and k in ("left", "right"):
                self.category = (self.category + (1 if k == "right" else -1)) % len(
                    CATEGORIES
                )
        elif self.modal:
            super().key(k)
        elif not self.game:
            if k in ("l", "p"):
                self.category = 0
                self.show("ranks" if k == "l" else "stats")
            elif k == "f":
                self.open_practice(KINDS[self.index])
            elif k not in ("n", "d", "s", "new", "reset"):
                super().key(k)
        elif self.game.done and (k == "enter" or k == "n" and not self.ranked):
            self.open_practice(self.game.kind, new=True)
        elif not self.ranked and (
            k == "reset" or k == "r" and (self.game.done or not self.game.typing)
        ):
            kind = self.game.kind
            self.practice[kind] = self.game = Game(
                kind, self.game.seed, self.config[kind]
            )
        elif not self.ranked and (k == "new" or k == "n" and not self.game.typing):
            self.open_practice(self.game.kind, new=True)
        else:
            super().key(k)

    def status(self, s, g, label, timer):
        if g.note:
            note = g.note.removesuffix(" or restart") if self.ranked else g.note
            s.center(s.h - 4, note, "a")
        mode = "Ranked" if self.ranked else "Practice"
        if g.kind == "five":
            label = f"Five · guess {len(g.guesses)}/{g.attempts}{timer}"
        s.center(s.h - 3, f"{label} · {mode} · {self.day}", "m")

    def finished_panel(self, s):
        g = self.game
        s.center(s.h - 4, g.done, "g" if g.outcome == "won" else "a", bold=True)
        if self.ranked:
            attempt = self.attempts[g.kind]
            if attempt.saved is None:
                s.center(s.h - 3, "Saving ranked result…", "m")
            elif not attempt.saved:
                s.center(
                    s.h - 3, "Result not saved · ranking unavailable", "r", bold=True
                )
            else:
                me = self.snapshot["boards"].get(g.kind, {}).get("me")
                rank = f" · rank #{me['rank']}" if me else ""
                s.center(
                    s.h - 3, f"Official time {duration(attempt.elapsed_ms)}{rank}", "a"
                )
        else:
            s.center(s.h - 3, "Practice · unranked", "m")
        s.bar(s.h - 2, [("Enter", "new practice", "enter"), ("Esc", "home", "esc")])

    def progress(self, kind):
        if kind in self.games:
            attempt = self.attempts[kind]
            if not self.games[kind].done:
                return "·  In progress", "a"
            if attempt.saved is None:
                return "Saving…", "m"
            if not attempt.saved:
                return "Result not saved", "r"
        if not self.snapshot:
            return "Practice", "m"
        previous = self.snapshot.get("attempts", {}).get(kind, {})
        status = previous.get("status")
        if status == "won":
            return "✓  " + duration(previous["elapsed_ms"]), "g"
        if status == "lost":
            return f"×  {previous['guesses']}/6", "r"
        if status or kind in self.practice_only:
            return "Practice only", "m"
        return GAMES[kind][1], "d"

    def home(self, s):
        step = 2 if s.h >= 30 else 1
        y = (s.h - 21 - (len(KINDS) - 1) * (step - 1)) // 2
        x = s.cx - 23
        for i, row in enumerate(LOGO):
            s.center(y + i, row, "a", bold=True)
        alias = self.snapshot["alias"] if self.snapshot else "Practice only"
        s.center(y + 4, f"Daily · {self.day} UTC · {alias}", "f")
        icons = [s.glyphs[0], s.glyphs[2], "└", "▥", "6", "×", "?"]
        for i, kind in enumerate(KINDS):
            row = y + 6 + i * step
            active = i == self.index
            bg = "k" if active else "b"
            action = ("open", kind)
            state, color = self.progress(kind)
            s.put(x, row, " " * 46, "m", bg, action=action)
            s.put(x + 1, row, f"{i + 1}  {icons[i]}", "a", bg, True, action)
            s.put(x + 7, row, GAMES[kind][0], "f" if active else "m", bg, True, action)
            s.put(x + 45 - len(state), row, state, color, bg, action=action)
        if self.snapshot:
            solved = sum(
                a["status"] == "won" for a in self.snapshot.get("attempts", {}).values()
            )
            streak = self.snapshot["stats"]["streak"]
            s.center(
                row + 2, f"{solved}/{len(KINDS)} solved · {streak} day streak", "g"
            )
            s.center(row + 4, "Disconnecting forfeits unfinished ranked games.", "m")
        else:
            s.center(row + 2, "Rankings unavailable · practice only", "a")
            s.center(row + 4, "Practice results are not saved.", "m")
        s.bar(
            row + 6,
            [
                ("Enter", "play", "enter"),
                ("f", "practice", "f"),
                ("a", "archive", "a"),
                ("?", "help", "?"),
            ],
        )
        s.bar(
            row + 8,
            [
                ("l", "ranks", "l"),
                ("p", "stats", "p"),
                ("t", "theme", "theme"),
                ("q", "quit", "q"),
            ],
        )

    def overlay(self, s):
        if self.locked:
            title = (
                "Connecting…"
                if self.modal == "connecting"
                else f"Starting {GAMES[KINDS[self.index]][0]}…"
            )
            s.center(s.cy, title, "a", bold=True)
        elif self.modal == "failed":
            s.center(s.cy - 1, "Could not reserve a ranked attempt.", "a")
            s.bar(
                s.cy + 1,
                [
                    ("Enter", "retry", "enter"),
                    ("p", "practice", "p"),
                    ("Esc", "home", "esc"),
                ],
            )
        elif self.modal in ("ranks", "stats"):
            y = (s.h - 21) // 2
            if self.snapshot:
                if self.modal == "stats":
                    self.stats_panel(s, y)
                else:
                    self.ranks_panel(s, y)
                from datetime import UTC, datetime

                stamp = datetime.fromtimestamp(self.snapshot["as_of_ms"] / 1000, UTC)
                s.center(y + 18, f"Updated {stamp:%Y-%m-%d %H:%M:%S} UTC", "m")
            else:
                s.center(s.cy, "Rankings and stats unavailable · practice only", "a")
            items = [("Esc", "home", "esc")]
            if self.modal == "ranks" and self.snapshot:
                items = [("←", "previous", "left"), ("→", "next", "right")] + items
            s.bar(y + 20, items)
        elif self.modal == "exit":
            s.center(s.cy - 2, "Leave boredom?", "a", bold=True)
            if any(not g.done for g in self.games.values()):
                s.center(s.cy, "Unfinished ranked games will be forfeited.", "r")
            elif any(a.saved is None for a in self.attempts.values()):
                s.center(s.cy, "A ranked result is still saving.", "a")
            s.bar(s.cy + 2, [("Enter", "quit", "enter"), ("Esc", "stay", "esc")])
        elif self.modal == "?":
            self.guide(s)
        else:
            super().overlay(s)

    def guide(self, s):
        g = self.game
        y = s.cy - 7
        title = GAMES[g.kind][0] if g else "boredom   /   daily play"
        s.center(y, title, "a", bold=True)
        if g:
            lines = [
                line
                for line in GAMES[g.kind][2].split("|")
                if not line.startswith("i ")
            ]
            if g.kind in ("binary", "crowns"):
                lines.append("Press c to check the board.")
            lines += [
                "",
                "Lowercase letters to type · P style · Q home"
                if g.typing
                else "Arrows or hjkl to move · Space to pick · u undo",
                "` settings · Ctrl-T theme · Esc home",
            ]
            if self.ranked:
                lines += [
                    "",
                    "Ranked timers keep running on every screen.",
                    "Disconnecting forfeits unfinished ranked games.",
                ]
            else:
                lines.append("Ctrl-N new practice · Ctrl-R restart")
        else:
            lines = [
                f"Choose 1–{len(KINDS)}, use ↑ ↓ and Enter, or click.",
                "One ranked attempt per puzzle each UTC day.",
                "Ranked timers keep running on every screen.",
                "Disconnecting forfeits unfinished ranked games.",
                "",
                "Press a for the calendar or f for practice.",
                "Practice scores never count towards rankings.",
                "Press l for ranks or p for your statistics.",
                "Use ← → to browse each leaderboard.",
                "",
                "Ctrl-T changes the theme for this session.",
            ]
        for i, line in enumerate(lines):
            s.center(y + 2 + i, line, "f")
        s.bar(s.h - 2, [("t", "theme", "theme"), ("Esc", "back", "esc")])

    def stats_panel(self, s, y):
        stats = self.snapshot["stats"]
        played, won = stats["played"], stats["won"]
        s.center(y, "Your stats", "a", bold=True)
        s.center(y + 1, self.snapshot["alias"], "g")
        entries = [
            ("Games played", played),
            ("Puzzles solved", won),
            ("Success rate", f"{won / played:.1%}" if played else "—"),
            ("Current streak", f"{stats['streak']} days"),
            ("Longest streak", f"{stats['longest_streak']} days"),
            ("Daily sweeps", stats["sweeps"]),
        ]
        for i, (label, value) in enumerate(entries):
            s.center(y + 3 + i, f"{label:<22}{value!s:>14}", "f")
        s.center(y + 10, f"{'Game':<16}{'Best':>10}{'Average':>10}", "a", bold=True)
        for i, kind in enumerate(KINDS):
            game = (stats.get("games") or {}).get(kind, {})
            best = duration(game.get("best_ms"))
            avg = duration(game.get("avg_ms"))
            s.center(y + 11 + i, f"{GAMES[kind][0]:<16}{best:>10}{avg:>10}", "f")

    def ranks_panel(self, s, y):
        category = CATEGORIES[self.category]
        name = "Overall" if category == "overall" else GAMES[category][0]
        board = self.snapshot["boards"].get(category, {})
        top, me = board.get("top") or [], board.get("me")
        s.center(y, f"Daily ranks · {name}", "a", bold=True)
        s.center(y + 1, self.day + " UTC", "m")
        extra = {"overall": "Solved", "five": "Tries  Pts"}.get(category, "")

        def line(rank, alias, detail, elapsed):
            return f"{rank:>6}  {alias:<18.18}{detail:>11}{elapsed:>9}"

        def render(row, where):
            detail = ""
            if category == "overall":
                detail = f"{row['solved']}/{len(KINDS)}"
            elif category == "five" and row.get("guesses"):
                tries = row["guesses"]
                points = 100 - 10 * max(0, tries - 3)
                detail = f"{tries}/6  {points:>3}"
            mine = me and me["rank"] == row["rank"]
            text = line(row["rank"], row["alias"], detail, duration(row["elapsed_ms"]))
            s.center(where, text, "g" if mine else "f", bold=bool(mine))

        s.center(y + 3, line("Rank", "Player", extra, "Time"), "a", bold=True)
        for i, row in enumerate(top[:10]):
            render(row, y + 4 + i)
        if not top:
            s.center(y + 8, "No solves yet today.", "m")
        if me and not any(r["rank"] == me["rank"] for r in top[:10]):
            render(me, y + 15)
        elif not me:
            s.center(y + 15, "You have no score here yet.", "m")
