"""Channel-local, unranked Wordle archive. Only the owner can resume their letters."""

import asyncio
import sqlite3
import time
from weakref import WeakValueDictionary

from boredom.puzzles import feedback


class FiveArchive:
    def __init__(self, recaps):
        self.recaps = recaps
        self.db = recaps.db if recaps else sqlite3.connect(":memory:")
        self.scope = recaps.scope if recaps else "practice"
        self.changed = WeakValueDictionary()
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS five_archive(
                scope TEXT, room TEXT, day TEXT, player TEXT, name TEXT,
                words TEXT, marks TEXT, hard INTEGER, outcome TEXT, updated INTEGER,
                PRIMARY KEY(scope, room, day, player));
            CREATE INDEX IF NOT EXISTS five_history ON five_archive(scope, room, player, updated);
        """)

    def history(self, room, player):
        rows = self.db.execute(
            """SELECT day, length(marks)/5, outcome FROM five_archive
               WHERE scope=? AND room=? AND player=? ORDER BY updated""",
            (self.scope, room, player),
        )
        return {day: [count, result] for day, count, result in rows}

    def resume(self, active, room, player, retry):
        active.request.update(room=room, player=player)
        row = self.db.execute(
            """SELECT words, hard, outcome FROM five_archive
               WHERE scope=? AND room=? AND day=? AND player=?""",
            (self.scope, room, active.request["day"], player),
        ).fetchone()
        if not row:
            return
        if retry and row[2]:
            active.request["practice"] = True
            return
        active.game.hard = bool(row[1])
        for guess in row[0].split():
            active.apply(guess)

    def record(self, active, name):
        req, g = active.request, active.game
        if req.get("practice"):
            return
        marks = "".join(str(m) for w in g.guesses for m in feedback(g.answer, w))
        with self.db:
            self.db.execute(
                """INSERT INTO five_archive VALUES (?,?,?,?,?,?,?,?,?,?)
                   ON CONFLICT(scope,room,day,player) DO UPDATE SET
                   name=excluded.name, words=excluded.words, marks=excluded.marks,
                   outcome=excluded.outcome, updated=excluded.updated
                   WHERE five_archive.outcome IS NULL AND
                         length(excluded.marks) = length(five_archive.marks) + 5""",
                (
                    self.scope,
                    req["room"],
                    req["day"],
                    req["player"],
                    name,
                    " ".join(g.guesses),
                    marks,
                    g.hard,
                    g.outcome,
                    time.time_ns(),
                ),
            )
        event = self.changed.pop((req["room"], req["day"]), None)
        if event:
            event.set()

    async def players(self, room, player, day, since):
        # Long-poll only while a visible board is watching this date.
        rows = self.db.execute(
            """SELECT player, name, marks, hard, outcome, updated FROM five_archive
               WHERE scope=? AND room=? AND day=? ORDER BY updated""",
            (self.scope, room, day),
        ).fetchall()
        version = str(rows[-1][-1]) if rows else "0"
        if since == version:
            event = self.changed.setdefault((room, day), asyncio.Event())
            try:
                await asyncio.wait_for(event.wait(), timeout=14)
            except TimeoutError:
                return {"version": version}
            return await self.players(room, player, day, None)
        people = [
            {
                "name": name,
                "me": pid == player,
                "marks": marks,
                "hard": bool(hard),
                "outcome": result,
            }
            for pid, name, marks, hard, result, _ in rows
        ]
        photos = (
            self.recaps.portraits({p["name"] for p in people}) if self.recaps else {}
        )
        return {"version": version, "players": people, "photos": photos}
