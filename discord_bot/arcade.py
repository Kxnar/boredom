"""The Discord client uses the same ranked API and puzzle generator as SSH."""

import asyncio
import hmac
import os
import time
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from urllib.parse import urlsplit

import aiohttp

from boredom import archive, wordle
from boredom.games import Game
from boredom.remix import open_game

from .boards import HELP, TILES, TITLES, grid, moves


def utcnow():
    return datetime.now(UTC)


def clock(ms):
    return f"{ms // 60000:02}:{ms // 1000 % 60:02}.{ms % 1000:03}"


class Unavailable(Exception):
    pass


class Worker:
    def __init__(self, http, guild):
        self.http = http
        self.url = os.environ["BOREDOM_API_URL"].rstrip("/")
        url = urlsplit(self.url)
        if (
            (
                url.scheme != "https"
                and not (
                    url.scheme == "http"
                    and url.hostname in ("127.0.0.1", "localhost", "::1")
                )
            )
            or not url.hostname
            or url.username
        ):
            raise ValueError("Use an HTTPS Worker URL or local development server")
        self.token = os.environ["BOREDOM_API_SECRET"]
        self.identity = os.environ["BOREDOM_IDENTITY_SECRET"].encode()
        self.scope = (
            "discord:"
            + hmac.digest(self.identity, f"guild/{guild}".encode(), "sha256").hex()
        )
        self.seed = os.environ["BOREDOM_SEED_SECRET"].encode()
        if (
            not all([self.token, self.identity, self.seed])
            or self.identity == self.seed
        ):
            raise ValueError("Configure API, identity and puzzle secrets")

    def daily_seed(self, day):
        return hmac.digest(self.seed, f"v1/{day}".encode(), "sha256").hex()[:24]

    def player(self, user_id, day, username):
        pid = hmac.digest(
            self.identity, f"{self.scope}/{user_id}".encode(), "sha256"
        ).hex()
        return {"player_id": pid, "day": day, "username": username, "scope": self.scope}

    async def post(self, path, payload):
        for attempt in range(4):
            try:
                async with self.http.post(
                    self.url + "/v1/" + path,
                    json=payload,
                    allow_redirects=False,
                    headers={"Authorization": "Bearer " + self.token},
                    timeout=4,
                ) as response:
                    if response.status == 200:
                        return await response.json()
                    if response.status == 409:
                        raise Unavailable(
                            "That daily attempt has already been used or expired."
                        )
                    if response.status < 500 and response.status != 429:
                        break
            except (aiohttp.ClientError, TimeoutError, ValueError):
                pass
            if attempt < 3:
                await asyncio.sleep(0.2 * 2**attempt)
        raise Unavailable("The score service is unavailable. Try again shortly.")


@dataclass
class Round:
    user_id: int
    game: Game
    alias: str
    request: dict
    started: float
    elapsed: int = 0
    last_move: float | None = None
    saved: bool = False
    revision: int = 0

    @property
    def replay(self):
        return self.request.get("replay")

    @property
    def key(self):
        return (self.user_id, "archive" if self.replay else self.game.kind)

    def active_ms(self):
        if self.last_move is None:
            return self.elapsed
        return self.elapsed + min(
            60000, max(0, int((time.monotonic() - self.last_move) * 1000))
        )

    def touch(self):
        if self.game.kind != "five" and not self.game.done:
            self.pause()
            self.last_move = time.monotonic()

    def pause(self):
        self.elapsed = self.active_ms()
        self.last_move = None

    def result(self):
        g = self.game
        if g.kind == "five" and g.outcome == "won":
            return "Solved"
        return g.done

    def content(self):
        g = self.game
        if self.replay:
            title = f"**{archive.TITLES.get(g.kind, 'Five')}** · {self.request['day']} · Unranked"
        else:
            title = f"**{TITLES[g.kind]}** · {self.request['day']} UTC · `{self.alias}`"
        if hasattr(g, "record_number") and (g.done or self.replay):
            title += f" · Wordle #{g.record_number} ({g.record_day})"
        if g.done:
            score = (
                f"{len(g.guesses)}/6 guesses"
                if g.kind == "five"
                else clock(self.elapsed)
            )
            state = f"**{self.result()}** · {score}"
            if not self.replay:
                state += (
                    " · Saved"
                    if self.saved
                    else " · Save pending. Run /arcade play again to retry."
                )
        else:
            state = (g.note + "\n" if g.note else "") + HELP[g.kind]
        return f"{title}\n{grid(g)}\n{state}"

    def apply(self, text, options=None):
        if self.game.done:
            return
        game = self.game
        self.touch()
        for key in ("auto", "notes", "prune", "repeat", "trim", "dead"):
            if key in game.options:
                value = (options or {}).get(key)
                game.options[key] = (
                    value if type(value) is bool else key not in ("notes", "prune")
                )
        if text == "check" and game.kind in ("binary", "crowns", "sudoku"):
            game.key("c")
        elif text == "undo" and not self.game.typing:
            self.game.undo()
        else:
            moves(self.game, text)
        self.revision += 1
        if self.game.done:
            self.pause()
            if game.kind != "five":
                self.elapsed = max(1, self.elapsed)

    async def save(self, worker):
        g = self.game
        if self.replay or not g.done or self.saved:
            return
        await worker.post(
            "attempts/finish",
            self.request
            | {
                "status": g.outcome,
                "elapsed_ms": None if g.kind == "five" else self.elapsed,
                "feedback": g.five_feedback,
                "guesses": len(g.guesses) if g.kind == "five" else None,
            },
        )
        self.saved = True


class Arcade:
    def __init__(self, worker):
        self.worker = worker
        self.rounds = {}
        self.opening = set()

    def current(self, game):
        return self.rounds.get(game.key) is game and (
            time.monotonic() - game.started < 3600
            if game.replay
            else game.request["day"] == utcnow().date().isoformat()
        )

    def leave_board(self, uid):
        for active in self.rounds.values():
            if active.user_id == uid:
                active.pause()

    async def replay(self, uid, kind, day):
        self.leave_board(uid)
        # Keep at most one archive board per player, independent of every daily.
        try:
            if kind == "five":
                if type(day) is not str:
                    raise ValueError
                game = await asyncio.to_thread(
                    wordle.game, day, self.worker.daily_seed(day)
                )
            else:
                game = await asyncio.to_thread(open_game, day, kind)
        except ValueError as exc:
            raise Unavailable("That date or puzzle is unavailable.") from exc
        self.rounds = {k: r for k, r in self.rounds.items() if self.current(r)}
        request = {"day": day, "replay": uuid.uuid4().hex}
        active = Round(uid, game, "Archive", request, time.monotonic())
        self.rounds[active.key] = active
        return active

    async def open(self, uid, kind, username=None):
        day = utcnow().date().isoformat()
        key = uid, kind
        self.leave_board(uid)
        if key in self.opening:
            raise Unavailable("Your board is already opening.")
        self.opening.add(key)
        try:
            self.rounds = {k: r for k, r in self.rounds.items() if self.current(r)}
            active = self.rounds.get(key)
            if active and active.request["day"] == day:
                active.revision += 1
                await active.save(self.worker)
                return active
            player = self.worker.player(uid, day, username)
            snap = await self.worker.post("session", player)
            if kind in snap["attempts"]:
                raise Unavailable(
                    f"Daily attempt used for `{snap['alias']}`. Check /arcade ranks."
                )
            seed = self.worker.daily_seed(day)
            if kind == "five":
                try:
                    game = await asyncio.to_thread(wordle.daily, day, seed)
                except ValueError as exc:
                    raise Unavailable(
                        "Five’s history needs an archive update. No attempt used."
                    ) from exc
            else:
                game = await asyncio.to_thread(Game, kind, seed)
            request = player | {
                "game": kind,
                "attempt_id": str(uuid.uuid4()),
                "puzzle_version": 1,
            }
            reply = await self.worker.post("attempts/start", request)
            if reply["attempt_id"] != request["attempt_id"]:
                raise Unavailable("Could not confirm the attempt.")
            active = Round(uid, game, snap["alias"], request, time.monotonic())
            self.rounds[key] = active
            return active
        finally:
            self.opening.discard(key)


def rankings(snap, category):
    title = TITLES.get(category, "Overall")
    rows = snap["boards"][category]["top"][:10]
    lines = []
    for row in rows:
        detail = f" {row['solved']}/7" if category == "overall" else ""
        if category == "five":
            detail = f" {row['guesses']}/6"
        duration = (
            clock(row["elapsed_ms"]) if category != "five" and row["elapsed_ms"] else ""
        )
        lines.append(f"{row['rank']:>2}  {row['alias']:<16}{detail}  {duration}")
    table = "\n".join(lines) or "No solves yet today."
    return f"**{title}** · {snap['day']} UTC\n```\n{table}\n```"


def comparison(data, aliases):
    players = [
        {w["game"]: w for w in data["wins"] if w["alias"] == alias} for alias in aliases
    ]
    if not all(players):
        raise Unavailable(
            "Both players need a ranked win today. Check the Discord usernames."
        )
    lines = [f"**{data['day']} UTC** · A `{aliases[0]}` vs B `{aliases[1]}`", "```"]

    def row(label, pair):
        lines.append(f"{label:<12}{pair[0]:>10} {pair[1]:>10}")

    row("Game", ["A", "B"])
    for kind, title in TITLES.items():
        row(
            title,
            [
                "—"
                if kind not in p
                else f"{p[kind]['guesses']}/6"
                if kind == "five"
                else clock(p[kind]["elapsed_ms"])
                for p in players
            ],
        )
    row("Solved", [f"{len(p)}/7" for p in players])
    if any(set(p) - {"five"} for p in players):
        row(
            "Timed",
            [
                clock(sum(w["elapsed_ms"] for k, w in p.items() if k != "five"))
                if set(p) - {"five"}
                else "—"
                for p in players
            ],
        )
    lines.append("```")
    for player in players:
        if "five" in player:
            five = player["five"]
            lines.append(f"**{five['alias']}** · Five {five['guesses']}/6")
            marks = five["feedback"] or ""
            for i in range(0, len(marks), 5):
                lines.append("".join(TILES[int(m)] for m in marks[i : i + 5]))
    return "\n".join(lines)
