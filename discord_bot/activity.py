"""Loopback HTTP origin for the Discord Activity, sharing the bot's live rounds."""

import asyncio
import gzip
import hashlib
import json as jsonlib
import re
import secrets
import time
from contextlib import contextmanager
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path

import aiohttp
from aiohttp import web

from boredom import archive, settings, wordle
from boredom.hints import suggest
from boredom.puzzles import feedback
from boredom.remix import WORDS

from .arcade import Unavailable
from .boards import DAILY, DISPLAY
from .five import FiveArchive

ROOT = Path(__file__).resolve().parent.parent / "activity"
DISCORD = "https://discord.com/api/v10"
# Entries expire by themselves. The caps stop a flood of logins, launches or
# invites from growing the bot's memory before they do.
LIMITS = {"sessions": 1000, "pending": 1000, "invites": 1000}
# Discord's own proxy frames this page, so leave frame-ancestors to Discord.
# Scripts, styles and fonts are local files, and portraits are data URLs.
# Sent as Report-Only until desktop and mobile launches are verified inside
# Discord's iframe (check fonts, board input, invites and console reports
# before switching to Content-Security-Policy).
SECURITY = {
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Content-Security-Policy-Report-Only": (
        "default-src 'self'; img-src 'self' data:; object-src 'none'; "
        "base-uri 'none'; form-action 'none'"
    ),
}
_REAL_CALENDAR_DAYS = archive.calendar_days
_REAL_WORDLE_DATES = wordle.dates


def board(active, *, resume=False):
    """Only disclose information visible to this player at this point in play."""
    g = active.game
    data = {
        "kind": g.kind,
        "replay": active.replay,
        "size": g.n,
        "day": active.request["day"],
        "alias": active.alias,
        "revision": active.revision,
        "note": g.note,
        "outcome": g.outcome,
        "result": active.result(),
        "saved": active.saved,
        "undo": bool(g.history),
        "elapsed": None if g.kind == "five" else active.active_ms(),
        "running": active.last_move is not None,
    }
    if active.replay and g.kind != "five":
        data["edition"] = "Archived puzzle"
    if g.kind in WORDS:
        data["prompt"] = g.prompt()
        if g.kind == "ladder":
            ids = [g.row_id(i) for i in range(g.n)]
            data.update(
                stage=g.stage,
                reorder=g.stage == "sort",
                selected=g.pos,
                prompt=g.prompt()[:g.n],
                clue=g.ladder_clue() if not g.done else "",
                solved=[idx in g.solved for idx in ids],
                initials=[
                    g.rungs[idx][0][0] if idx in g.active_rows() else ""
                    for idx in ids
                ],
            )
        return data
    if g.kind == "five":
        data["hard"] = g.hard
        data["practice"] = active.request.get("practice", False)
        if hasattr(g, "record_number") and (active.replay or g.done):
            data["record"] = {"day": g.record_day, "number": g.record_number}
        data["guesses"] = [[word, feedback(g.answer, word)] for word in g.guesses]
        return data
    data["cells"] = g.board
    if resume and g.kind == "fusion":
        # Only prior positions the player has already seen, never the solution.
        data["history"] = [entry["board"] for entry in g.history]
    if g.kind in ("binary", "sudoku", "crowns"):
        data.update(
            errors=list(g.errors()),
            checked=list(g.checked),
            fixed=sorted(getattr(g, "fixed", ())),
        )
    if g.kind == "sudoku":
        data["pencil"] = {i: sorted(v) for i, v in g.pencil.items()}
    if g.kind == "binary":
        data["links"] = [[a, b, same] for (a, b), same in g.links.items()]
    elif g.kind == "crowns":
        data["regions"] = g.regions
    elif g.kind == "trails":
        found = g.found_words()
        data.update(
            path=g.path,
            found=g.found,
            starts=[w[0] for w in g.words],
            words=[w if w in found else "·" * len(w) for w in g.words],
        )
    elif g.kind == "circuit":
        data.update(path=g.path, walls=list(g.walls), labels=g.labels)
    elif g.kind == "patches":
        outlines = {">": "wide", "^": "tall", "=": "square", "": ""}
        data.update(
            pieces=[sorted(box) for box in g.pieces],
            labels={i: (area, outlines[hint]) for i, (area, hint) in g.labels.items()},
        )
    return data


@dataclass
class Session:
    uid: int
    instance: str
    expires: float
    confirmed: bool = False
    username: str | None = None
    avatar: str | None = None
    channel: int | None = None


def json(data, status=200, *, accept_gzip=False):
    body = jsonlib.dumps(data, separators=(",", ":")).encode("utf-8")
    headers = {"Cache-Control": "no-store"}
    if accept_gzip and len(body) > 256:
        body = gzip.compress(body, compresslevel=6)
        headers["Content-Encoding"] = "gzip"
        headers["Vary"] = "Accept-Encoding"
    return web.Response(
        body=body, status=status, content_type="application/json", headers=headers
    )


async def secure(request, response):
    response.headers.update(SECURITY)


class Activity:
    def __init__(self, arcade, app_id, guild, secret, token, recaps=None):
        self.recaps = recaps
        self.arcade = arcade
        self.app_id = str(app_id)
        self.guild = str(guild)
        self.secret = secret
        self.bot_token = token
        self.pending = {}
        self.launches = {}
        self.sessions = {}
        self._calendar_cache = None
        self.invites = {}
        self._next_login = 0.0

    @cached_property
    def five(self):
        return FiveArchive(self.recaps)

    def prewarm(self, uid=None, username=None, kind=None):
        self.arcade.prewarm(uid, username, kind)
        today = archive.today().isoformat()
        key = (today, archive.db_version())
        if (
            self._calendar_cache is None or self._calendar_cache[0] != key
        ) and archive.calendar_days is _REAL_CALENDAR_DAYS and wordle.dates is _REAL_WORDLE_DATES:
            self.arcade._track(asyncio.to_thread(self._build_calendar, today, key))

    def _build_calendar(self, today, key=None):
        dates = archive.calendar_days()
        dates.pop(today, None)
        for day in wordle.dates():
            dates.setdefault(day, []).append("five")
        payload = {
            "dates": dict(sorted(dates.items())),
            "games": DISPLAY,
            "rules": {
                **WORDS,
                "trails": "Trace words by tapping or dragging between neighbouring letters. Skip gaps. Undo to trim.",
            },
        }
        raw = jsonlib.dumps(payload, separators=(",", ":")).encode("utf-8")
        gz = gzip.compress(raw, compresslevel=6)
        if key is not None:
            self._calendar_cache = (key, raw, gz)
        return raw, gz

    async def _calendar_response(self, *, accept_gzip=False):
        today = archive.today().isoformat()
        use_cache = (
            archive.calendar_days is _REAL_CALENDAR_DAYS
            and wordle.dates is _REAL_WORDLE_DATES
        )
        if use_cache:
            key = (today, archive.db_version())
            cached = self._calendar_cache
            if cached and cached[0] == key:
                raw, gz = cached[1], cached[2]
            else:
                raw, gz = await asyncio.to_thread(self._build_calendar, today, key)
        else:
            raw, gz = await asyncio.to_thread(self._build_calendar, today, None)
        headers = {"Cache-Control": "no-store"}
        if accept_gzip:
            headers["Content-Encoding"] = "gzip"
            headers["Vary"] = "Accept-Encoding"
            return web.Response(
                body=gz, content_type="application/json", headers=headers
            )
        return web.Response(body=raw, content_type="application/json", headers=headers)

    def _results_data(self, snap, kind):
        scores = snap["boards"][kind]
        rows = list(scores["top"][:10])
        if scores["me"] and scores["me"] not in rows:
            rows.append(scores["me"])
        names = {row["alias"] for row in rows}
        return {
            "rows": rows,
            "alias": snap["alias"],
            "photos": self.recaps.portraits(names) if self.recaps else {},
        }

    async def _scores_data(self, uid, username=None):
        pacific = archive.today().isoformat()
        snap = await self.arcade.session(uid, pacific, username)
        attempts = {}
        for key, result in snap["attempts"].items():
            active = self.arcade.rounds.get((uid, key))
            attempts[key] = {
                "status": result["status"],
                "elapsed_ms": result.get("elapsed_ms"),
                "guesses": result.get("guesses"),
                "resumable": bool(active and self.arcade.current(active)),
            }
        return {
            "day": snap["day"],
            "alias": snap["alias"],
            "attempts": attempts,
            "pacific": pacific,
            "supplied": list(archive.BOARDS.get(pacific, {})),
            "confirmed": await asyncio.to_thread(archive.confirmed, pacific),
        }

    async def _attach_launch_data(self, response, session, kind, ranked, data):
        if kind == "five":
            return  # This archive does not need the ranked daily service.
        scores = None
        try:
            scores = await self._scores_data(session.uid, session.username)
            response["scores"] = scores
        except Unavailable:
            return
        if not (data and data.get("open") and kind in DAILY):
            return
        attempt = scores["attempts"].get(kind)
        available = kind in scores["supplied"] or kind in scores["confirmed"]
        if not ranked and (
            not available or (attempt and not attempt.get("resumable"))
        ):
            return
        if ranked and attempt and not attempt.get("resumable"):
            return
        try:
            active = await self.arcade.open(session.uid, kind, session.username)
        except Unavailable:
            return
        response["state"] = board(active, resume=True)
        response["scores"] = await self._scores_data(session.uid, session.username)

    @contextmanager
    def launching(self, uid):
        # Discord can load the iframe before the launch callback returns its ID.
        ready = self.launches[uid] = asyncio.Event()
        try:
            yield
        finally:
            ready.set()
            if self.launches.get(uid) is ready:
                del self.launches[uid]

    def remember(self, uid, instance, channel, kind, ranked=False):
        # LAUNCH_ACTIVITY has no custom payload. The callback identifies the
        # instance, and each participant may have requested a different game.
        self.expire()
        self.make_room("pending", uid)
        self.pending[uid] = (time.monotonic() + 120, instance, str(channel), kind, ranked)

    def expire(self):
        now = time.monotonic()
        self.pending = {k: v for k, v in self.pending.items() if v[0] > now}
        self.sessions = {k: v for k, v in self.sessions.items() if v.expires > now}
        self.invites = {k: v for k, v in self.invites.items() if v[0] > now}

    def make_room(self, name, key, *, allow_confirmed=True):
        """Evict the entries closest to expiry before adding one more.

        Returns False if no eligible entry can be evicted (for example, an
        unconfirmed login arriving when every session slot holds a confirmed
        player).
        """
        entries = getattr(self, name)
        excess = len(entries) - (key in entries) - LIMITS[name] + 1
        if excess <= 0:
            return True

        def age(k):
            v = entries[k]
            # Logins that never proved they belong to this server go first.
            return (v.confirmed, v.expires) if isinstance(v, Session) else v[0]

        eligible = [
            k
            for k in entries
            if k != key
            and (
                allow_confirmed
                or not isinstance(entries[k], Session)
                or not entries[k].confirmed
            )
        ]
        if len(eligible) < excess:
            return False
        for k in sorted(eligible, key=age)[:excess]:
            del entries[k]
        return True

    async def discord(self, path, auth=None, form=None):
        async with self.arcade.worker.http.request(
            "POST" if form else "GET",
            DISCORD + path,
            data=form,
            headers={"Authorization": auth} if auth else {},
            allow_redirects=False,
            timeout=5,
        ) as response:
            if response.status != 200:
                raise web.HTTPUnauthorized()
            return await response.json()

    async def login(self, data, *, accept_gzip=False):
        instance, code = data.get("instance"), data.get("code")
        if (
            not isinstance(code, str)
            or not code
            or not isinstance(instance, str)
            or not re.fullmatch(r"[\w-]{1,200}", instance)
        ):
            raise web.HTTPBadRequest()
        # Charge before the first await, including failed sign-ins. The origin
        # is behind a proxy, so use one budget without trusting IP headers.
        now = time.monotonic()
        if self._next_login + 0.5 > now + 15:
            raise web.HTTPTooManyRequests(headers={"Retry-After": "1"})
        self._next_login = max(now, self._next_login) + 0.5
        grant = await self.discord(
            "/oauth2/token",
            form={
                "client_id": self.app_id,
                "client_secret": self.secret,
                "grant_type": "authorization_code",
                "code": code,
            },
        )
        access = grant["access_token"]
        me = await self.discord("/users/@me", auth=f"Bearer {access}")
        self.expire()
        ticket = secrets.token_urlsafe(32)
        uid = int(me["id"])
        pending = self.pending.get(uid)
        matched = bool(pending and pending[1] == instance)
        if not self.make_room("sessions", ticket, allow_confirmed=matched):
            raise web.HTTPServiceUnavailable()
        session = self.sessions[ticket] = Session(
            uid,
            instance,
            time.monotonic() + 3600,
            username=me["username"],
            avatar=me.get("avatar"),
        )
        # Avoid an extra network round trip for a launch from a slash command.
        response = {"access_token": access, "ticket": ticket}
        if matched:
            self.confirm(session, pending[2])
            kind, ranked = self.pending.pop(uid)[3:]
            response["game"], response["ranked"] = kind, ranked
            await self._attach_launch_data(response, session, kind, ranked, data)
        return json(response, accept_gzip=accept_gzip)

    def confirm(self, session, channel):
        session.channel = int(channel) if channel and str(channel).isdigit() else None
        session.confirmed = True
        if self.recaps:
            self.recaps.remember(session.uid, session.username, session.avatar)

    async def launch(self, session, data=None, *, accept_gzip=False):
        ready = self.launches.get(session.uid)
        if ready:
            await ready.wait()
        self.expire()
        if session.expires <= time.monotonic():
            raise web.HTTPUnauthorized()
        pending = self.pending.get(session.uid)
        if pending and (pending[1] == session.instance or (
            not pending[1] and session.confirmed and session.channel is not None
            and pending[2] == str(session.channel)
        )):
            # A signed-in Discord user and the bot's launch receipt agree.
            self.confirm(session, pending[2])
        elif not session.confirmed:
            # Activity launcher, invited friend, refresh or missing receipt.
            info = await self.discord(
                f"/applications/{self.app_id}/activity-instances/{session.instance}",
                auth=f"Bot {self.bot_token}",
            )
            location = info.get("location", {})
            if (
                location.get("guild_id") != self.guild
                or str(session.uid) not in info.get("users", [])
                or info.get("instance_id") != session.instance
            ):
                raise web.HTTPForbidden()
            self.expire()
            if session.expires <= time.monotonic():
                raise web.HTTPUnauthorized()
            self.confirm(session, location.get("channel_id"))
            self.prewarm(session.uid, session.username)
            if pending and (pending[1] or pending[2] != location.get("channel_id")):
                pending = None
        else:
            response = {}
            if data and data.get("scores"):
                try:
                    response["scores"] = await self._scores_data(
                        session.uid, session.username
                    )
                except Unavailable:
                    pass
            return json(response, accept_gzip=accept_gzip)
        if pending and self.pending.get(session.uid) is pending:
            del self.pending[session.uid]
            response = {"game": pending[3], "ranked": pending[4]}
            if data and data.get("scores"):
                await self._attach_launch_data(
                    response, session, pending[3], pending[4], data
                )
            return json(response, accept_gzip=accept_gzip)
        response = {"game": None}
        invite = self.invites.get((session.channel, session.instance))
        if invite:
            return json({"game": "five", "day": invite[1]})
        if data and data.get("scores"):
            try:
                response["scores"] = await self._scores_data(
                    session.uid, session.username
                )
            except Unavailable:
                pass
        return json(response, accept_gzip=accept_gzip)

    async def api(self, request):
        accept_gzip = "gzip" in request.headers.get("Accept-Encoding", "")
        try:
            if request.content_type != "application/json":
                raise web.HTTPBadRequest()
            data = await request.json()
            if not isinstance(data, dict):
                raise web.HTTPBadRequest()
            action = request.match_info["action"]
            if action == "auth":
                return await self.login(data, accept_gzip=accept_gzip)
            self.expire()
            scheme, _, credential = request.headers.get("Authorization", "").partition(
                " "
            )
            session = self.sessions.get(credential) if scheme == "Bearer" else None
            if not session:
                raise web.HTTPUnauthorized()
            if session.confirmed and self.app_id != "practice":
                session.expires = time.monotonic() + 3600
            if action == "launch":
                return await self.launch(session, data, accept_gzip=accept_gzip)
            if not session.confirmed:
                raise web.HTTPForbidden()
            return await self.play(
                session.uid,
                action,
                data,
                session.username,
                session.channel,
                instance=session.instance,
                accept_gzip=accept_gzip,
            )
        except Unavailable as exc:
            return json({"error": str(exc)}, 409)
        except (aiohttp.ClientError, TimeoutError):
            raise web.HTTPServiceUnavailable() from None
        except (ValueError, TypeError, RecursionError, LookupError):
            raise web.HTTPBadRequest() from None

    async def play(
        self, uid, action, data, username=None, channel=None, *, instance=None, accept_gzip=False
    ):
        if action == "results":
            kind = data.get("game")
            if not isinstance(kind, str) or kind not in DAILY:
                raise web.HTTPBadRequest()
            pacific = archive.today().isoformat()
            snap = await self.arcade.session(uid, pacific, username, fresh=True)
            if snap["attempts"].get(kind, {}).get("status") not in ("won", "lost"):
                raise web.HTTPForbidden()
            return json(self._results_data(snap, kind), accept_gzip=accept_gzip)
        if action == "scores":
            return json(
                await self._scores_data(uid, username), accept_gzip=accept_gzip
            )
        if action == "calendar":
            return await self._calendar_response(accept_gzip=accept_gzip)
        kind = data.get("game")
        if not isinstance(kind, str):
            raise web.HTTPBadRequest()
        if kind == "five":
            # Channel comes from the verified launch receipt, never from the client.
            room = str(channel) if channel else f"private-{uid}"
            player = self.arcade.worker.player(
                uid, archive.today().isoformat(), username
            )
            player = player.get("player_id", str(uid))
            if action == "history":
                invite = self.invites.get((channel, instance))
                return json(
                    {
                        "history": self.five.history(room, player),
                        "invite": invite[1] if invite else None,
                    },
                    accept_gzip=accept_gzip,
                )
            if action == "players" and isinstance(data.get("day"), str):
                return json(
                    await self.five.players(
                        room, player, data["day"], data.get("since")
                    ),
                    accept_gzip=accept_gzip,
                )
        if action == "replay":
            replay = await self.arcade.replay(uid, kind, data.get("day"), username=username)
            if kind == "five":
                self.five.resume(replay, room, player, data.get("retry") is True)
            return json(board(replay), accept_gzip=accept_gzip)
        if action == "open" and kind in DAILY:
            return json(
                board(await self.arcade.open(uid, kind, username), resume=True),
                accept_gzip=accept_gzip,
            )
        if action not in ("move", "pause", "begin", "hint", "invite"):
            raise web.HTTPBadRequest()
        if data.get("replay") is not None:
            active = self.arcade.rounds.get((uid, "archive"))
            if (
                not active
                or active.replay != data["replay"]
                or active.game.kind != kind
            ):
                raise Unavailable("Archive game expired. Choose a date again.")
        elif kind in DAILY:
            active = self.arcade.rounds.get((uid, kind))
        else:
            raise web.HTTPBadRequest()
        if not active or not self.arcade.current(active):
            raise Unavailable("Your session ended. Reopen the puzzle.")
        if kind == "five" and active.request.get("room") != room:
            raise Unavailable("Reopen this puzzle in your channel.")
        if active.revision != data.get("revision") or active.request["day"] != data.get(
            "day"
        ):
            return json(board(active, resume=True), 409, accept_gzip=accept_gzip)
        if action == "invite":
            if kind != "five" or not instance or not channel:
                raise web.HTTPBadRequest()
            self.expire()
            self.make_room("invites", (channel, instance))
            self.invites[channel, instance] = (time.monotonic() + 1800, active.request["day"])
            return json({})
        if action == "hint":
            game = active.game
            if not active.replay or game.done or kind == "ladder":
                raise web.HTTPBadRequest()
            if kind == "trails":
                found = game.found_words()
                word = next(w for w in game.words if w not in found)
                return json({"hint": f"Look for {len(word)} letters starting with {word[:2]}."})
            if kind == "link":
                letter = next((c for c in game.targets[-1] if "A" <= c <= "Z"), "")
                return json({"hint": f"The category contains the letter {letter}."})
            return json(
                {"hint": " ".join(await asyncio.to_thread(suggest, active.game))}
            )
        if action == "pause":
            active.pause()
            return json({})
        if action == "begin":
            active.touch()
            return json({})
        options = data.get("options", {})
        if not isinstance(options, dict):
            raise web.HTTPBadRequest()
        text = data.get("move")
        if not isinstance(text, str) or not 1 <= len(text) <= 160 or not text.isascii():
            raise web.HTTPBadRequest()
        if not active.game.done:
            if kind == "five":
                before = len(active.game.guesses)
                if not before:
                    active.game.hard = options.get("hard") is True
            active.apply(text, options)
            if kind == "five" and len(active.game.guesses) > before:
                self.five.record(active, username or "Practice")
        if active.game.done:
            try:
                await self.arcade.finish(active, channel)
            except Unavailable:
                pass  # Retrying reuses the frozen outcome and original attempt ID.
        payload = board(active)
        if (
            active.game.done
            and not active.replay
            and active.saved
            and active.finish_snapshot
            and active.game.kind in DAILY
        ):
            payload["results"] = self._results_data(
                active.finish_snapshot, active.game.kind
            )
        return json(payload, accept_gzip=accept_gzip)

    def _assets(self):
        dist = ROOT / "dist"
        required = {name: dist / name for name in ("app.js", "style.css")}
        if not all(path.is_file() for path in required.values()):
            raise RuntimeError(
                "Build the Activity first with npm ci and npm run build in activity/"
            )
        content_types = {
            "js": "application/javascript; charset=utf-8",
            "css": "text/css; charset=utf-8",
        }
        assets = {}
        hashed_names = {}
        for name, path in required.items():
            raw = path.read_bytes()
            gz_path = dist / (name + ".gz")
            gz = (
                gz_path.read_bytes()
                if gz_path.is_file()
                else gzip.compress(raw, compresslevel=9)
            )
            stem, ext = name.rsplit(".", 1)
            digest = hashlib.sha256(raw).hexdigest()[:10]
            hashed = f"{stem}.{digest}.{ext}"
            hashed_names[name] = hashed
            ctype = content_types[ext]
            assets[hashed] = (raw, gz, ctype, "public, max-age=31536000, immutable")
            assets[name] = (raw, gz, ctype, "no-cache")

        # esbuild fingerprints the fonts. Only archive players request them.
        for font in dist.glob("*.woff2"):
            assets[font.name] = (font.read_bytes(), None, "font/woff2", "public, max-age=31536000, immutable")

        html_template = (ROOT / "index.html").read_text(encoding="utf-8").replace("__APP_ID__", self.app_id)
        html_template = html_template.replace(
            'href="./style.css"', f'href="./{hashed_names["style.css"]}"'
        ).replace(
            'src="./app.js"', f'src="./{hashed_names["app.js"]}"'
        )

        # The terminal and Activity use the same play aids and defaults.
        fields = {
            kind: [
                row
                for row in settings.fields(kind)
                if row[0] not in settings.PUZZLE
                and not (kind == "five" and row[0] == "timer")
            ]
            for kind in settings.SIZES
        }
        html_template = html_template.replace(
            "__OPTIONS__", jsonlib.dumps(fields, separators=(",", ":"))
        )
        return assets, html_template

    def application(self):
        marker = ROOT / ".release"
        version = marker.stat().st_mtime_ns if marker.exists() else None
        assets, html_template = self._assets()
        previous_assets = {}
        index_cache = {"key": None, "etag": None, "raw": None, "gz": None}

        async def index(request):
            nonlocal version, assets, previous_assets, html_template
            if marker.exists() and (stamp := marker.stat().st_mtime_ns) != version:
                updated, html_template = self._assets()
                previous_assets, assets, version = assets, updated, stamp
            today = archive.today().isoformat()
            key = (today, archive.db_version(), version)
            if index_cache["key"] != key:
                today_info = {
                    "day": today,
                    "supplied": list(archive.BOARDS.get(today, {})),
                    "confirmed": await asyncio.to_thread(archive.confirmed, today),
                }
                # A new build may have arrived while confirmed() was running.
                if key[-1] != version:
                    return await index(request)
                rendered = html_template.replace(
                    "__TODAY__", jsonlib.dumps(today_info, separators=(",", ":"))
                ).encode("utf-8")
                index_cache["key"] = key
                index_cache["etag"] = (
                    '"' + hashlib.sha256(rendered).hexdigest()[:16] + '"'
                )
                index_cache["raw"] = rendered
                index_cache["gz"] = gzip.compress(rendered, compresslevel=6)
            headers = {
                "Cache-Control": "no-cache",
                "ETag": index_cache["etag"],
                "Vary": "Accept-Encoding",
            }
            if request.headers.get("If-None-Match") == index_cache["etag"]:
                return web.Response(status=304, headers=headers)
            if "gzip" in request.headers.get("Accept-Encoding", ""):
                headers["Content-Encoding"] = "gzip"
                return web.Response(
                    body=index_cache["gz"],
                    content_type="text/html",
                    charset="utf-8",
                    headers=headers,
                )
            return web.Response(
                body=index_cache["raw"],
                content_type="text/html",
                charset="utf-8",
                headers=headers,
            )

        async def asset(request):
            name = request.match_info["name"]
            entry = assets.get(name) or previous_assets.get(name)
            if not entry:
                raise web.HTTPNotFound()
            raw, gz, ctype, cache_control = entry
            if gz is None:
                return web.Response(body=raw, headers={"Cache-Control": cache_control}, content_type=ctype)
            headers = {"Cache-Control": cache_control, "Vary": "Accept-Encoding"}
            if "gzip" in request.headers.get("Accept-Encoding", ""):
                headers["Content-Encoding"] = "gzip"
                return web.Response(body=gz, headers=headers, content_type=ctype.split(";")[0], charset="utf-8")
            return web.Response(body=raw, headers=headers, content_type=ctype.split(";")[0], charset="utf-8")

        app = web.Application(client_max_size=8192)
        app.on_response_prepare.append(secure)
        app.router.add_get("/", index)
        app.router.add_get("/{name}", asset)
        app.router.add_post("/api/{action}", self.api)
        return app

    async def listen(self):
        runner = web.AppRunner(self.application(), access_log=None)
        await runner.setup()
        await web.TCPSite(runner, "127.0.0.1", 8877).start()
        return runner
