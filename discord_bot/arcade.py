"""Discord ranks dated puzzles separately from the generated SSH challenges."""

import asyncio
import hmac
import os
import time
import uuid
from dataclasses import dataclass
from urllib.parse import urlsplit

import aiohttp

from boredom import archive, wordle
from boredom.games import Game, Stroke
from boredom.remix import open_game

from .boards import DAILY, DISPLAY, HELP, TILES, grid, moves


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
        # Isolate old generated results from the new Pacific-date standings.
        self.scope = (
            "discord:"
            + hmac.digest(self.identity, f"pacific/guild/{guild}".encode(), "sha256").hex()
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
    result_channel: int | None = None
    announced: bool = False
    started_remote: bool = True
    start_task: asyncio.Task | None = None
    start_error: Exception | None = None
    finish_snapshot: dict | None = None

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
            title = f"**{DISPLAY[g.kind]}** · {self.request['day']} · Unranked"
        else:
            title = (
                f"**{DISPLAY[g.kind]}** · {self.request['day']} PT · `{self.alias}`"
            )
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
        if (self.replay and game.kind == "ladder" and game.stage != "sort"
                and text in ("!hint", "!reveal")):
            answer = game.rungs[game.row_id(game.pos)][0]
            if text == "!hint":
                game.note = f"Starts with {answer[0]} · {game.ladder_clue()}"
            else:
                game.guess(answer)
        elif game.kind == "trails" and text.startswith("trace "):
            # A drag submits one complete candidate, independent of prior taps.
            game.path = []
            game.stroke = Stroke("trace", 0)
            try:
                found = len(game.found)
                moves(game, text[6:])
                if len(game.found) == found and game.stroke.recorded:
                    game.undo()
                game.path = []
            finally:
                game.stroke = None
        elif text == "check" and game.kind in ("binary", "crowns", "sudoku"):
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

    async def ensure_started(self, worker):
        if self.replay or self.started_remote:
            return
        if self.start_task is not None:
            await self.start_task
            if self.started_remote:
                return
        if isinstance(self.start_error, Unavailable) and "already been used" in str(
            self.start_error
        ):
            raise self.start_error
        reply = await worker.post("attempts/start", self.request)
        if reply["attempt_id"] != self.request["attempt_id"]:
            raise Unavailable("Could not confirm the attempt.")
        self.started_remote = True
        self.start_error = None

    async def save(self, worker):
        g = self.game
        if self.replay or not g.done or self.saved:
            return
        await self.ensure_started(worker)
        snap = await worker.post(
            "attempts/finish",
            self.request
            | {
                "status": g.outcome,
                "elapsed_ms": None if g.kind == "five" else self.elapsed,
                "feedback": g.five_feedback,
                "guesses": len(g.guesses) if g.kind == "five" else None,
            },
        )
        if isinstance(snap, dict) and "boards" in snap:
            self.finish_snapshot = snap
        self.saved = True


class Arcade:
    def __init__(self, worker):
        self.worker = worker
        self.rounds = {}
        self.opening = set()
        self.publish = None
        self._sessions = {}
        self._session_tasks = {}
        self._bg_tasks = set()
        self._warmed_key = None

    def _track(self, coro):
        task = asyncio.create_task(coro)
        self._bg_tasks.add(task)
        task.add_done_callback(self._bg_tasks.discard)
        return task

    async def close(self):
        if self._bg_tasks:
            await asyncio.gather(*list(self._bg_tasks), return_exceptions=True)

    def _copy_snap(self, snap):
        if not isinstance(snap, dict):
            return snap
        copied = dict(snap)
        if isinstance(snap.get("attempts"), dict):
            copied["attempts"] = {
                k: dict(v) if isinstance(v, dict) else v
                for k, v in snap["attempts"].items()
            }
        return copied

    SESSION_CACHE_LIMIT = 1000

    def _cache_session(self, uid, day, snap):
        if not isinstance(snap, dict) or "attempts" not in snap:
            return
        now = time.monotonic()
        if self._sessions:
            self._sessions = {
                k: v
                for k, v in self._sessions.items()
                if k[1] == day and now - v[1] < 300
            }
        key = (uid, day)
        excess = len(self._sessions) - (key in self._sessions) - self.SESSION_CACHE_LIMIT + 1
        if excess > 0:
            for old in sorted(
                (k for k in self._sessions if k != key),
                key=lambda k: self._sessions[k][1],
            )[:excess]:
                del self._sessions[old]
        self._sessions[key] = (self._copy_snap(snap), now)

    def cached_session(self, uid, day):
        entry = self._sessions.get((uid, day))
        if entry and time.monotonic() - entry[1] < 300:
            return entry[0]
        return None

    async def session(self, uid, day, username=None, *, fresh=False):
        if not fresh:
            cached = self.cached_session(uid, day)
            if cached is not None:
                return cached
        key = (uid, day)
        task = self._session_tasks.get(key)
        if task is None or fresh:
            player = self.worker.player(uid, day, username)

            async def fetch():
                try:
                    snap = await self.worker.post("session", player)
                    self._cache_session(uid, day, snap)
                    return self.cached_session(uid, day) or snap
                finally:
                    if self._session_tasks.get(key) is current:
                        del self._session_tasks[key]

            current = asyncio.create_task(fetch())
            self._session_tasks[key] = current
            task = current
        return await task

    def warm_today(self):
        day = archive.today().isoformat()
        version = (day, archive.db_version())
        if self._warmed_key == version:
            return
        self._warmed_key = version

        def build():
            kinds = set(archive.BOARDS.get(day, ())) | set(archive.confirmed(day))
            for kind in kinds:
                try:
                    open_game(day, kind)
                except ValueError:
                    pass

        self._track(asyncio.to_thread(build))

    def prewarm(self, uid=None, username=None, kind=None):
        self.warm_today()
        if uid is None:
            return
        if isinstance(self.worker, Worker) and self.worker.http is None:
            return
        if username is None and isinstance(self.worker, Worker):
            return
        day = archive.today().isoformat()
        if self.cached_session(uid, day) is not None or (uid, day) in self._session_tasks:
            return

        async def warm_player():
            try:
                await self.session(uid, day, username)
            except (Unavailable, Exception):
                pass

        self._track(warm_player())

    async def _reserve(self, active, post):
        try:
            reply = await post("attempts/start", active.request)
            if reply["attempt_id"] != active.request["attempt_id"]:
                raise Unavailable("Could not confirm the attempt.")
            active.started_remote = True
            active.start_error = None
        except Unavailable as exc:
            active.start_error = exc
            if "already been used" in str(exc):
                self._sessions.pop((active.user_id, active.request["day"]), None)
                if self.rounds.get(active.key) is active and not active.game.done:
                    self.rounds.pop(active.key, None)
        except Exception as exc:
            active.start_error = exc

    async def finish(self, active, channel_id=None):
        if active.replay or not active.game.done:
            return
        if active.result_channel is None:
            active.result_channel = channel_id
        await active.save(self.worker)
        if active.saved:
            day = active.request["day"]
            if active.finish_snapshot:
                self._cache_session(active.user_id, day, active.finish_snapshot)
            else:
                cached = self.cached_session(active.user_id, day)
                if cached is not None:
                    g = active.game
                    cached["attempts"][g.kind] = {
                        "status": g.outcome,
                        "elapsed_ms": None if g.kind == "five" else active.elapsed,
                        "guesses": len(g.guesses) if g.kind == "five" else None,
                    }
        if (
            active.saved
            and active.result_channel
            and self.publish
            and not active.announced
        ):
            active.announced = True
            self.publish(active)

    def current(self, game):
        return self.rounds.get(game.key) is game and (
            time.monotonic() - game.started < 3600
            if game.replay
            else game.request["day"] == archive.today().isoformat()
        )

    def leave_board(self, uid):
        for active in self.rounds.values():
            if active.user_id == uid:
                active.pause()

    async def replay(self, uid, kind, day, *, username=None):
        today = archive.today().isoformat()
        if kind != "five" and (type(day) is not str or day > today):
            raise Unavailable("Daily puzzles enter the archive at midnight Pacific.")
        if day == today and kind in DAILY:
            active = self.rounds.get((uid, kind))
            if active and self.current(active) and not active.saved:
                raise Unavailable("Finish your daily attempt before retrying.")
            snap = await self.session(uid, day, username)
            if kind not in snap["attempts"] or (uid, kind) in self.opening:
                raise Unavailable("Play the daily puzzle before retrying.")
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
        if kind not in DAILY:
            raise Unavailable("Choose a date in the Wordle archive.")
        day = archive.today().isoformat()
        key = uid, kind
        self.leave_board(uid)
        if key in self.opening:
            raise Unavailable("Your board is already opening.")
        self.opening.add(key)
        try:
            self.rounds = {k: r for k, r in self.rounds.items() if self.current(r)}
            active = self.rounds.get(key)
            if active and active.request["day"] == day:
                if active.start_error and not active.started_remote and "already been used" in str(active.start_error):
                    self.rounds.pop(key, None)
                    raise active.start_error
                active.revision += 1
                await self.finish(active)
                return active
            player = self.worker.player(uid, day, username)
            had_cache = self.cached_session(uid, day) is not None
            snap = (
                self.cached_session(uid, day)
                if had_cache
                else await self.session(uid, day, username)
            )
            if kind in snap["attempts"]:
                raise Unavailable(
                    f"Daily attempt used for `{snap['alias']}`. Check /arcade ranks."
                )
            try:
                game = await asyncio.to_thread(open_game, day, kind)
            except ValueError as exc:
                raise Unavailable("Today's puzzle is pending. No attempt used.") from exc
            request = player | {
                "game": kind,
                "attempt_id": str(uuid.uuid4()),
                "puzzle_version": 1,
            }
            if had_cache:
                active = Round(
                    uid,
                    game,
                    snap["alias"],
                    request,
                    time.monotonic(),
                    started_remote=False,
                )
                snap["attempts"][kind] = {
                    "status": "started",
                    "elapsed_ms": None,
                    "guesses": None,
                }
                self.rounds[key] = active
                active.start_task = self._track(self._reserve(active, self.worker.post))
                return active
            reply = await self.worker.post("attempts/start", request)
            if reply["attempt_id"] != request["attempt_id"]:
                raise Unavailable("Could not confirm the attempt.")
            snap["attempts"][kind] = {
                "status": "started",
                "elapsed_ms": None,
                "guesses": None,
            }
            active = Round(uid, game, snap["alias"], request, time.monotonic())
            self.rounds[key] = active
            return active
        finally:
            self.opening.discard(key)


def rankings(snap, category):
    title = DISPLAY.get(category, "Overall")
    rows = snap["boards"][category]["top"][:10]
    lines = []
    for row in rows:
        detail = f" {row['solved']}/9" if category == "overall" else ""
        if category == "five":
            detail = f" {row['guesses']}/6"
        duration = (
            clock(row["elapsed_ms"]) if category != "five" and row["elapsed_ms"] else ""
        )
        lines.append(f"{row['rank']:>2}  {row['alias']:<16}{detail}  {duration}")
    table = "\n".join(lines) or "No solves yet today."
    return f"**{title}** · {snap['day']} PT\n```\n{table}\n```"


def comparison(data, aliases):
    players = [
        {w["game"]: w for w in data["wins"] if w["alias"] == alias} for alias in aliases
    ]
    if not all(players):
        raise Unavailable(
            "Both players need a ranked win today. Check the Discord usernames."
        )
    lines = [f"**{data['day']} PT** · A `{aliases[0]}` vs B `{aliases[1]}`", "```"]

    def row(label, pair):
        lines.append(f"{label:<12}{pair[0]:>10} {pair[1]:>10}")

    row("Game", ["A", "B"])
    for kind, title in DAILY.items():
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
    row("Solved", [f"{len(p)}/9" for p in players])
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
            lines.append(f"**{five['alias']}** · Wordle {five['guesses']}/6")
            marks = five["feedback"] or ""
            for i in range(0, len(marks), 5):
                lines.append("".join(TILES[int(m)] for m in marks[i : i + 5]))
    return "\n".join(lines)
