"""Loopback HTTP origin for the Discord Activity, sharing the bot's live rounds."""

import asyncio
import re
import secrets
import time
from dataclasses import dataclass
from pathlib import Path

import aiohttp
from aiohttp import web

from boredom import archive
from boredom.puzzles import feedback
from boredom.remix import WORDS

from .arcade import Unavailable, utcnow
from .boards import TITLES

ROOT = Path(__file__).resolve().parent.parent / "activity"
DISCORD = "https://discord.com/api/v10"


def board(active):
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
        "result": g.done,
        "saved": active.saved,
        "undo": bool(g.history),
        "elapsed": active.elapsed
        if g.done
        else int((time.monotonic() - active.started) * 1000),
    }
    if g.kind in WORDS:
        data["prompt"] = g.prompt()
        return data
    if g.kind == "five":
        data["guesses"] = [[word, feedback(g.answer, word)] for word in g.guesses]
        return data
    data["cells"] = g.board
    if g.kind in ("binary", "sudoku", "crowns"):
        data.update(errors=list(g.errors()), fixed=sorted(getattr(g, "fixed", ())))
    if g.kind == "binary":
        data["links"] = [[a, b, same] for (a, b), same in g.links.items()]
    elif g.kind == "crowns":
        data["regions"] = g.regions
    elif g.kind == "trails":
        found = g.found_words()
        data.update(
            path=g.path,
            found=g.found,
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


def json(data, status=200):
    return web.json_response(data, status=status, headers={"Cache-Control": "no-store"})


class Activity:
    def __init__(self, arcade, app_id, guild, secret, token):
        self.arcade = arcade
        self.app_id = str(app_id)
        self.guild = str(guild)
        self.secret = secret
        self.bot_token = token
        self.pending = {}
        self.sessions = {}

    def remember(self, uid, instance, channel, kind):
        # LAUNCH_ACTIVITY has no custom payload. The callback identifies the
        # instance, and each participant may have requested a different game.
        self.expire()
        self.pending[uid] = (time.monotonic() + 120, instance, str(channel), kind)

    def expire(self):
        now = time.monotonic()
        self.pending = {k: v for k, v in self.pending.items() if v[0] > now}
        self.sessions = {k: v for k, v in self.sessions.items() if v.expires > now}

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

    async def login(self, data):
        instance, code = data.get("instance"), data.get("code")
        if (
            not isinstance(code, str)
            or not code
            or not isinstance(instance, str)
            or not re.fullmatch(r"[\w-]{1,200}", instance)
        ):
            raise web.HTTPBadRequest()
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
        session = self.sessions[ticket] = Session(
            uid, instance, time.monotonic() + 3600
        )
        # Avoid an extra network round trip for a launch from a slash command.
        response = {"access_token": access, "ticket": ticket}
        pending = self.pending.get(uid)
        if pending and pending[1] == instance:
            session.confirmed = True
            response["game"] = self.pending.pop(uid)[3]
        return json(response)

    async def launch(self, session):
        pending = self.pending.get(session.uid)
        if pending and pending[1] == session.instance:
            # A signed-in Discord user and the bot's launch receipt agree.
            session.confirmed = True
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
            session.confirmed = True
            if pending and (pending[1] or pending[2] != location.get("channel_id")):
                pending = None
        else:
            return json({})
        if pending and self.pending.get(session.uid) is pending:
            del self.pending[session.uid]
            return json({"game": pending[3]})
        return json({"game": None})

    async def api(self, request):
        try:
            if request.content_type != "application/json":
                raise web.HTTPBadRequest()
            data = await request.json()
            if not isinstance(data, dict):
                raise web.HTTPBadRequest()
            action = request.match_info["action"]
            if action == "auth":
                return await self.login(data)
            self.expire()
            scheme, _, credential = request.headers.get("Authorization", "").partition(
                " "
            )
            session = self.sessions.get(credential) if scheme == "Bearer" else None
            if not session:
                raise web.HTTPUnauthorized()
            if action == "launch":
                return await self.launch(session)
            if not session.confirmed:
                raise web.HTTPForbidden()
            return await self.play(session.uid, action, data)
        except Unavailable as exc:
            return json({"error": str(exc)}, 409)
        except (aiohttp.ClientError, TimeoutError):
            raise web.HTTPServiceUnavailable() from None
        except (ValueError, TypeError, KeyError):
            raise web.HTTPBadRequest() from None

    async def play(self, uid, action, data):
        if action == "scores":
            worker = self.arcade.worker
            snap = await worker.post(
                "session", worker.player(uid, utcnow().date().isoformat())
            )
            return json(
                {
                    "day": snap["day"],
                    "boards": snap["boards"],
                    "alias": snap["alias"],
                    "attempts": snap["attempts"],
                }
            )
        if action == "calendar":
            return json(
                {
                    "dates": await asyncio.to_thread(archive.calendar_days),
                    "games": archive.TITLES,
                    "rules": {
                        **WORDS,
                        "trails": "Trace words by tapping or dragging between neighbouring letters. Skip gaps. Undo to trim.",
                    },
                }
            )
        kind = data.get("game")
        if not isinstance(kind, str):
            raise web.HTTPBadRequest()
        if action == "replay":
            return json(board(await self.arcade.replay(uid, kind, data.get("day"))))
        if action == "open" and kind in TITLES:
            return json(board(await self.arcade.open(uid, kind)))
        if action != "move":
            raise web.HTTPBadRequest()
        if data.get("replay") is not None:
            active = self.arcade.rounds.get((uid, "archive"))
            if (
                not active
                or active.replay != data["replay"]
                or active.game.kind != kind
            ):
                raise Unavailable("Archive game expired. Choose a date again.")
        elif kind in TITLES:
            active = self.arcade.rounds.get((uid, kind))
        else:
            raise web.HTTPBadRequest()
        if not active or not self.arcade.current(active):
            raise Unavailable("Your session ended. Reopen the puzzle.")
        text = data.get("move")
        if not isinstance(text, str) or not 1 <= len(text) <= 160 or not text.isascii():
            raise web.HTTPBadRequest()
        if active.revision != data.get("revision") or active.request["day"] != data.get(
            "day"
        ):
            return json(board(active), 409)
        if not active.game.done:
            active.apply(text)
        if active.game.done:
            try:
                await active.save(self.arcade.worker)
            except Unavailable:
                pass  # Retrying reuses the frozen outcome and original attempt ID.
        return json(board(active))

    def application(self):
        files = {
            name: ROOT / "dist" / name for name in ("app.js", "style.css", "sdk.js")
        }
        if not all(path.is_file() for path in files.values()):
            raise RuntimeError(
                "Build the Activity first with npm ci and npm run build in activity/"
            )
        html = (ROOT / "index.html").read_text().replace("__APP_ID__", self.app_id)

        async def index(request):
            return web.Response(
                text=html,
                content_type="text/html",
                headers={"Cache-Control": "no-cache"},
            )

        async def asset(request):
            path = files.get(request.match_info["name"])
            if not path:
                raise web.HTTPNotFound()
            return web.FileResponse(
                path,
                headers={
                    "Cache-Control": "public, max-age=3600"
                    if path.name == "sdk.js"
                    else "no-cache"
                },
            )

        app = web.Application(client_max_size=8192)
        app.router.add_get("/", index)
        app.router.add_get("/{name}", asset)
        app.router.add_post("/api/{action}", self.api)
        return app

    async def listen(self):
        runner = web.AppRunner(self.application(), access_log=None)
        await runner.setup()
        await web.TCPSite(runner, "127.0.0.1", 8877).start()
        return runner
