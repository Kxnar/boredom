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

from boredom import archive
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
    def __init__(self, http):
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
        self.seed = os.environ["BOREDOM_SEED_SECRET"].encode()
        if (
            not all([self.token, self.identity, self.seed])
            or self.identity == self.seed
        ):
            raise ValueError("Configure API, identity and puzzle secrets")

    def daily_seed(self, day):
        return hmac.digest(self.seed, f"v1/{day}".encode(), "sha256").hex()[:24]

    def player(self, user_id, day):
        pid = hmac.digest(self.identity, f"discord/{user_id}".encode(), "sha256").hex()
        return {"player_id": pid, "day": day}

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
    elapsed: int | None = None
    saved: bool = False
    revision: int = 0

    @property
    def replay(self):
        return self.request.get("replay")

    @property
    def key(self):
        return (self.user_id, "archive" if self.replay else self.game.kind)

    def content(self):
        g = self.game
        if self.replay:
            title = f"**{archive.TITLES[g.kind]}** · {self.request['day']} PT · Remix · Unranked"
        else:
            title = f"**{TITLES[g.kind]}** · {self.request['day']} UTC · `{self.alias}`"
        if g.done:
            state = f"**{g.done}** · {clock(self.elapsed)}"
            if not self.replay:
                state += (
                    " · Saved"
                    if self.saved
                    else " · Save pending. Run /arcade play again to retry."
                )
        else:
            state = (g.note + "\n" if g.note else "") + HELP[g.kind]
        return f"{title}\n{grid(g)}\n{state}"

    def apply(self, text):
        if self.game.done:
            return
        if text == "undo" and not self.game.typing:
            self.game.undo()
        else:
            moves(self.game, text)
        self.revision += 1
        if self.game.done:
            self.elapsed = max(1, int((time.monotonic() - self.started) * 1000))

    async def save(self, worker):
        g = self.game
        if self.replay or not g.done or self.saved:
            return
        await worker.post(
            "attempts/finish",
            self.request
            | {
                "status": g.outcome,
                "elapsed_ms": self.elapsed,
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
        return (
            self.rounds.get(game.key) is game and time.monotonic() - game.started < 3600
        )

    async def replay(self, uid, kind, day):
        # Keep at most one archive board per player, independent of every daily.
        try:
            game = await asyncio.to_thread(open_game, day, kind)
        except ValueError as exc:
            raise Unavailable("That date or puzzle is unavailable.") from exc
        self.rounds = {k: r for k, r in self.rounds.items() if self.current(r)}
        request = {"day": day, "replay": uuid.uuid4().hex}
        active = Round(uid, game, "Archive", request, time.monotonic())
        self.rounds[active.key] = active
        return active

    async def open(self, uid, kind):
        day = utcnow().date().isoformat()
        key = uid, kind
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
            player = self.worker.player(uid, day)
            snap = await self.worker.post("session", player)
            if kind in snap["attempts"]:
                raise Unavailable(
                    f"Daily attempt used for `{snap['alias']}`. Check /arcade ranks."
                )
            game = await asyncio.to_thread(Game, kind, self.worker.daily_seed(day))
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
    rows = snap["boards"][category]["top"]
    lines = []
    for row in rows:
        detail = f" {row['solved']}/7" if category == "overall" else ""
        if category == "five":
            detail = f" {row['guesses']}/6"
        lines.append(
            f"{row['rank']:>2}  {row['alias']:<13}{detail}  {clock(row['elapsed_ms'])}"
        )
    table = "\n".join(lines) or "No solves yet today."
    return f"**{title}** · {snap['day']} UTC\n```\n{table}\n```"


def comparison(data, aliases):
    players = [
        {w["game"]: w for w in data["wins"] if w["alias"] == alias} for alias in aliases
    ]
    if not all(players):
        raise Unavailable(
            "Both aliases need a ranked win today. Check the dashboard names."
        )
    lines = [f"**{data['day']} UTC** · A `{aliases[0]}` vs B `{aliases[1]}`", "```"]

    def row(label, pair):
        lines.append(f"{label:<12}{pair[0]:>10} {pair[1]:>10}")

    row("Game", ["A", "B"])
    for kind, title in TITLES.items():
        row(
            title, [clock(p[kind]["elapsed_ms"]) if kind in p else "—" for p in players]
        )
    row("Solved", [f"{len(p)}/7" for p in players])
    row("Total", [clock(sum(w["elapsed_ms"] for w in p.values())) for p in players])
    lines.append("```")
    for player in players:
        if "five" in player:
            five = player["five"]
            lines.append(f"**{five['alias']}** · Five {five['guesses']}/6")
            marks = five["feedback"] or ""
            for i in range(0, len(marks), 5):
                lines.append("".join(TILES[int(m)] for m in marks[i : i + 5]))
    return "\n".join(lines)
