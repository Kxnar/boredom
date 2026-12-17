"""One recap after the first Boredom command of each Pacific day in this guild."""

import asyncio
import base64
import logging
import os
import re
import sqlite3
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path

import aiohttp
import discord

from boredom import archive

from .arcade import Unavailable
from .boards import DISPLAY as TITLES
from .cards import render, result_card, score

log = logging.getLogger("discord.boredom")


def summary(data, members):
    wins = data["wins"]
    streak = data["streak"]
    title = (
        f"🔥 **{streak} day{'s' if streak != 1 else ''} in a row!** Yesterday’s results"
    )
    lines = [title]
    seen = set()
    ids = []

    def name(row):
        uid = members.get(row["player_id"])
        if uid and uid not in seen and len(ids) < 100:
            seen.add(uid)
            ids.append(uid)
            return f"<@{uid}>"
        return f"`{row['username']}`"

    # Give every player a single mention, even when they won several games.
    for kind, game in TITLES.items():
        leaders = [row for row in wins if row["game"] == kind and row["rank"] == 1]
        if leaders:
            best = ", ".join(name(row) for row in leaders[:3])
            extra = f" +{len(leaders) - 3}" if len(leaders) > 3 else ""
            lines.append(f"🏆 **{game}**  {score(leaders[0])}  {best}{extra}")
    others = []
    for row in wins:
        uid = members.get(row["player_id"])
        if not uid or uid in seen:
            continue
        if len(ids) >= 100 or len("\n".join(lines)) + len(" ".join(others)) > 1840:
            break
        others.append(name(row))
    lines.append(
        "Congratulations to everyone who solved!"
        + (" " + " ".join(others) if others else "")
    )
    return "\n".join(lines), ids


class Recaps:
    def __init__(self, worker, guild, path=None):
        self.worker = worker
        self.guild = guild
        self.lock = asyncio.Lock()
        self.done = None
        self.tasks = set()
        self.fetching = set()
        if path is None:
            base = Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local/state"))
            folder = Path(
                os.environ.get("STATE_DIRECTORY", base / "boredom" / "discord")
            )
            folder.mkdir(mode=0o700, parents=True, exist_ok=True)
            path = folder / "recaps.sqlite"
        self.db = sqlite3.connect(path)
        if path != ":memory:":
            self.db.execute("PRAGMA journal_mode=WAL")
            self.db.execute("PRAGMA synchronous=NORMAL")
        self._seen_day = None
        self._seen = set()
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS members(
                scope TEXT, player TEXT, uid TEXT, username TEXT, avatar TEXT, photo BLOB, seen TEXT,
                PRIMARY KEY(scope,player));
            CREATE TABLE IF NOT EXISTS posted(scope TEXT, day TEXT, PRIMARY KEY(scope,day));
        """)
        self.scope = worker.scope
        with self.db:
            self.db.execute("DELETE FROM members WHERE seen < date('now','-3 days')")

    async def close(self):
        for task in self.tasks:
            task.cancel()
        await asyncio.gather(*self.tasks, return_exceptions=True)
        self.db.close()

    def remember(self, uid, name, avatar):
        # Only verified Discord identities reach here. IDs stay on the bot host.
        today = archive.today().isoformat()
        if avatar and not re.fullmatch(r"(?:a_)?[0-9a-f]{32}", avatar):
            avatar = None
        if self._seen_day != today:
            self._seen_day = today
            self._seen.clear()
        seen_key = (uid, name, avatar)
        if seen_key in self._seen:
            return
        player = self.worker.player(uid, today, name)["player_id"]
        with self.db:
            self.db.execute(
                """
              INSERT INTO members(scope,player,uid,username,avatar,seen) VALUES(?,?,?,?,?,?)
              ON CONFLICT(scope,player) DO UPDATE SET username=excluded.username,
                photo=CASE WHEN avatar IS excluded.avatar THEN photo END,
                avatar=excluded.avatar,seen=excluded.seen
            """,
                (self.scope, player, str(uid), name, avatar, today),
            )
        has_photo = bool(
            self.db.execute(
                "SELECT 1 FROM members WHERE scope=? AND player=? AND photo IS NOT NULL",
                (self.scope, player),
            ).fetchone()
        )
        if has_photo:
            self._seen.add(seen_key)
        elif player not in self.fetching:
            self.fetching.add(player)
            task = asyncio.create_task(self.download(player, uid, avatar))
            self.tasks.add(task)
            task.add_done_callback(self.tasks.discard)

    async def download(self, player, uid, avatar):
        path = (
            f"avatars/{uid}/{avatar}.png"
            if avatar
            else f"embed/avatars/{(uid >> 22) % 6}.png"
        )
        try:
            async with self.worker.http.get(
                f"https://cdn.discordapp.com/{path}?size=128",
                allow_redirects=False,
                timeout=5,
            ) as result:
                if result.status != 200:
                    return
                photo = await result.read()
                if not photo.startswith(b"\x89PNG\r\n\x1a\n") or len(photo) > 100000:
                    return
                with self.db:
                    self.db.execute(
                        "UPDATE members SET photo=? WHERE scope=? AND player=? AND avatar IS ?",
                        (photo, self.scope, player, avatar),
                    )
        except (aiohttp.ClientError, TimeoutError, sqlite3.Error):
            log.warning("Avatar unavailable, using initials")
        finally:
            self.fetching.discard(player)

    def portraits(self, names):
        result = {}
        for name in names:
            row = self.db.execute(
                "SELECT photo FROM members WHERE scope=? AND username=? AND photo IS NOT NULL ORDER BY seen DESC LIMIT 1",
                (self.scope, name),
            ).fetchone()
            if row:
                result[name] = "data:image/png;base64," + base64.b64encode(
                    row[0]
                ).decode("ascii")
        return result

    def publish_result(self, client, active):
        if active.replay or not active.saved or active.game.kind == "five":
            return
        task = asyncio.create_task(self.send_result(client, active))
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)

    async def send_result(self, client, active):
        try:
            channel = client.get_channel(active.result_channel)
            if channel is None:
                channel = await client.fetch_channel(active.result_channel)
            if getattr(getattr(channel, "guild", None), "id", None) != self.guild:
                return
            player = active.request["player_id"]
            row = self.db.execute(
                "SELECT photo FROM members WHERE scope=? AND player=? AND uid=?",
                (self.scope, player, str(active.user_id)),
            ).fetchone()
            photo = row[0] if row else None
            kind = active.game.kind
            day = date.fromisoformat(active.request["day"])
            number = (day - archive.FIRST[kind]).days + 1
            title = f"{TITLES[kind]} #{number}"
            won = active.game.outcome == "won"
            name = active.alias
            verb = "solved" if won else "ran out of guesses on"
            elapsed = score({"game": kind, "elapsed_ms": active.elapsed})
            text = f"<@{active.user_id}> {verb} **{title}** in **{elapsed}**" + (
                " 🎉" if won else ""
            )
            stream = await asyncio.to_thread(
                result_card, name, kind, active.elapsed, won, photo, number
            )
            kwargs = {
                "view": client.play_games[kind],
                "allowed_mentions": discord.AllowedMentions(
                    users=[discord.Object(id=active.user_id)],
                    roles=False,
                    everyone=False,
                    replied_user=False,
                ),
            }
            with closing(
                discord.File(
                    stream,
                    filename=f"daily-{kind}.png",
                    description=f"{name} {verb} {title} in {elapsed}",
                )
            ) as upload:
                try:
                    await channel.send(text, file=upload, **kwargs)
                except discord.Forbidden:
                    await channel.send(text, **kwargs)
        except (
            discord.HTTPException,
            aiohttp.ClientError,
            TimeoutError,
            sqlite3.Error,
            OSError,
            ValueError,
        ):
            log.warning("Could not post daily result. The score was saved.")

    async def announce(self, channel, view):
        if (
            not channel
            or getattr(getattr(channel, "guild", None), "id", None) != self.guild
        ):
            return
        async with self.lock:
            day = (archive.today() - timedelta(days=1)).isoformat()
            if (
                self.done == day
                or self.db.execute(
                    "SELECT 1 FROM posted WHERE scope=? AND day=?", (self.scope, day)
                ).fetchone()
            ):
                return
            try:
                data = await self.worker.post("recap", {"scope": self.scope})
            except Unavailable:
                log.warning("Recap unavailable, will retry on the next game")
                return
            if data["day"] != day:
                return
            if not data["wins"]:
                self.done = day
                return
            members = {}
            photos = {}
            for key, uid, photo in self.db.execute(
                "SELECT player,uid,photo FROM members WHERE scope=? AND seen>=?",
                (self.scope, day),
            ):
                members[key] = int(uid)
                if photo:
                    photos[key] = photo
            text, users = summary(data, members)
            allowed = discord.AllowedMentions(
                everyone=False,
                roles=False,
                replied_user=False,
                users=[discord.Object(id=x) for x in users],
            )
            upload = None
            try:
                stream = await asyncio.to_thread(render, day, data["wins"], photos)
                upload = discord.File(
                    stream,
                    filename=f"boredom-{day}.png",
                    description="Yesterday’s puzzle leaders, by game",
                )
            except (ValueError, OSError):
                log.warning("Could not render the recap, sending text only")
            # Reserve before delivery. A timeout after a successful POST must
            # never turn the next command into a second set of notifications.
            with self.db:
                if not self.db.execute(
                    "INSERT OR IGNORE INTO posted VALUES(?,?)", (self.scope, day)
                ).rowcount:
                    return
                self.db.execute(
                    "DELETE FROM members WHERE seen < date('now','-3 days')"
                )
            kwargs = {"allowed_mentions": allowed, "view": view}
            try:
                if upload:
                    try:
                        await channel.send(text, file=upload, **kwargs)
                    except discord.Forbidden:
                        await channel.send(text, **kwargs)
                else:
                    await channel.send(text, **kwargs)
                self.done = day
            except discord.HTTPException as exc:
                if exc.status in (400, 403, 404):
                    with self.db:
                        self.db.execute(
                            "DELETE FROM posted WHERE scope=? AND day=?",
                            (self.scope, day),
                        )
                log.warning("Could not post server recap (Discord %s)", exc.code)
            finally:
                if upload:
                    upload.close()
