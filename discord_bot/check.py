"""Offline bot tests. Run with python -m unittest discord_bot.check."""

import asyncio
import json
import os
import tempfile
import time
import unittest
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import discord
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from boredom import archive
from boredom.games import Game
from boredom.puzzles import square

from .__main__ import SHORTCUTS, Boredom, Menu, Move, Panel, PlayToday, show_archive
from .activity import Activity
from .arcade import Arcade, Round, Unavailable, Worker, comparison
from .boards import DAILY, TITLES, yesterday
from .preview import Practice


def solution(g):
    def pos(i):
        return square(i, g.n)

    if g.kind == "five":
        return g.answer
    if g.kind == "circuit":
        return "".join(
            {1: "R", -1: "L", g.n: "D", -g.n: "U"}[b - a]
            for a, b in zip(g.solution, g.solution[1:])
        )
    if g.kind == "fusion":
        return " ".join(f"{pos(a)}:{pos(b)}" for a, b in g.solution)
    if g.kind == "patches":
        return " ".join(f"{pos(min(b))}:{pos(max(b))}" for b in g.solution)
    if g.kind == "crowns":
        return " ".join(pos(i) for i in g.solution)
    return " ".join(
        f"{pos(i)}={v}" for i, v in enumerate(g.solution) if i not in g.fixed
    )


class ReleaseData(unittest.TestCase):
    def test_staged_bot_rejects_modified_word_pool(self):
        import shutil
        import subprocess
        import sys

        root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as td:
            for name in ("discord_bot", "boredom"):
                package = Path(td) / name
                package.mkdir()
                for source in (root / name).glob("*.py"):
                    shutil.copyfile(source, package / source.name)
            shutil.copytree(root / "boredom/data", Path(td) / "boredom/data")
            command = [sys.executable, "-X", "utf8", "-c", "import discord_bot.__main__, boredom.collect"]
            subprocess.run(command, cwd=td, check=True)
            path = Path(td) / "boredom/data/wordle-5-guess.txt"
            path.write_bytes(b"wrong" + path.read_bytes()[5:])
            result = subprocess.run(command, cwd=td, capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("Unexpected contents in wordle-5-guess.txt", result.stderr)


class Games(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        from test_archive import samples

        puzzles = samples()
        self.enterContext(patch.object(archive, "today", return_value=date(2026, 12, 8)))
        self.enterContext(patch.object(archive, "lookup", side_effect=lambda day, kind: puzzles[kind]))
        self.enterContext(patch.object(archive, "confirmed", return_value=list(DAILY)))
        self.enterContext(
            patch(
                "boredom.wordle.daily", side_effect=lambda day, seed: Game("five", seed)
            )
        )
        with patch.dict(
            os.environ,
            BOREDOM_API_URL="http://localhost:8787",
            BOREDOM_API_SECRET="test",
            BOREDOM_IDENTITY_SECRET="identity",
            BOREDOM_SEED_SECRET="puzzles",
        ):
            self.worker = Worker(None, 13)

    def test_all_boards(self):
        for kind in TITLES:
            for seed in ("123", "abc", "board-15"):
                with self.subTest(kind=kind, seed=seed):
                    game = Game(kind, seed)
                    active = Round(
                        123, game, "fern-bb22", {"day": "2026-12-15"}, time.monotonic()
                    )
                    self.assertNotIn(seed + " ", active.content())
                    active.apply("Z9=8")
                    self.assertTrue(game.note)
                    for token in solution(game).split():
                        active.apply(token)
                    self.assertEqual(game.outcome, "won", active.content())
                    self.assertLess(len(active.content()), 2000)

    def test_yesterday_uses_dated_answers(self):
        for kind in TITLES:
            answer = yesterday(kind, date(2026, 1, 1))
            archive.lookup.assert_called_with("2025-12-31", kind)
            self.assertIn("2025-12-31 PT", answer)
            self.assertLess(len(answer), 2000)

    async def test_pacific_daily_uses_archive_and_never_falls_back(self):
        worker = Practice()
        arcade = Arcade(worker)
        with patch.object(archive, "lookup", return_value=None), self.assertRaises(Unavailable):
            await arcade.open(1, "binary")
        self.assertFalse(worker.attempts)
        active = await arcade.open(1, "binary")
        self.assertEqual(active.request["day"], "2026-12-08")
        with self.assertRaises(Unavailable):
            await arcade.replay(1, "binary", "2026-12-08")
        with patch.object(archive, "today", return_value=date(2026, 12, 9)):
            self.assertFalse(arcade.current(active))
            replay = await arcade.replay(1, "binary", "2026-12-08")
            self.assertEqual(replay.game.board, active.game.board)
            self.assertEqual(replay.game.links, active.game.links)

    async def test_word_replay_hints(self):
        service = Activity(Arcade(Practice()), 1, 2, "secret", "bot")
        for kind in ("trails", "link"):
            data = {"day": "2026-12-07", "game": kind}
            state = json.loads((await service.play(1, "replay", data)).text)
            data.update(revision=state["revision"], replay=state["replay"])
            hint = json.loads((await service.play(1, "hint", data)).text)
            self.assertTrue(hint["hint"])

    async def test_daily_retry_preserves_the_ranked_result(self):
        worker = Practice()
        arcade = Arcade(worker)
        day = archive.today().isoformat()
        with self.assertRaises(Unavailable):
            await arcade.replay(1, "crowns", day)
        daily = await arcade.open(1, "crowns")
        for token in solution(daily.game).split():
            daily.apply(token)
        await arcade.finish(daily)
        result = worker.attempts["crowns"].copy()
        retry = await arcade.replay(1, "crowns", day)
        self.assertTrue(retry.replay)
        self.assertIs(arcade.rounds[1, "crowns"], daily)
        self.assertFalse(retry.game.done)
        for token in solution(retry.game).split():
            retry.apply(token)
        await arcade.finish(retry)
        self.assertTrue(retry.game.done)
        self.assertEqual(worker.attempts["crowns"], result)

    async def test_commands_and_inputs(self):
        client = discord.Client(intents=discord.Intents.none())
        tree = discord.app_commands.CommandTree(client)
        group = Boredom(self.worker)
        tree.add_command(group, guild=discord.Object(id=1))
        definitions = group.to_dict(tree)["options"]
        self.assertEqual(
            {o["name"] for o in definitions},
            {"play", "ssh", "compare", "ranks", "answers", "archive", "menu"},
        )
        self.assertEqual(len(definitions[0]["options"][0]["choices"]), 6)

        async def respond(path, data):
            if path == "session":
                return {"alias": "amber-ab12", "attempts": {}}
            if path == "attempts/start":
                return data
            self.assertEqual(path, "attempts/finish")
            self.assertNotIn("solution", data)
            self.assertIsNone(data["feedback"])
            return {}

        self.worker.post = AsyncMock(side_effect=respond)
        arcade = group.arcade
        game = await arcade.open(123, "crowns")
        self.assertIs(game, await arcade.open(123, "crowns"))
        panel = Panel(arcade, game)
        self.assertEqual([b.label for b in panel.children], ["Move", "Undo"])
        modal = Move(panel)
        modal.text._value = solution(game.game)
        interaction = SimpleNamespace(
            user=SimpleNamespace(id=456),
            response=AsyncMock(),
            edit_original_response=AsyncMock(),
        )
        await modal.on_submit(interaction)
        self.assertFalse(game.game.done)
        interaction.user.id = 123
        await modal.on_submit(interaction)
        self.assertTrue(game.saved)
        await modal.on_submit(interaction)
        self.assertEqual(self.worker.post.await_count, 3)
        self.assertIsNone(interaction.edit_original_response.await_args.kwargs["view"])

    async def test_shortcuts(self):
        client = discord.Client(intents=discord.Intents.none())
        tree = discord.app_commands.CommandTree(client)
        guild = discord.Object(id=13)
        group = Boredom(self.worker)
        group.register(tree, guild)
        self.assertIn("arcade", [cmd.name for cmd in tree.get_commands(guild=guild)])
        self.assertNotIn("wend", SHORTCUTS)
        for name, kind in {
            "tango": "binary",
            "binairo": "binary",
            "queens": "crowns",
            "zip": "circuit",
            "patchwork": "patches",
            "sumbreak": "fusion",
            "wordle": "five",
            "mini-sudoku": "sudoku",
        }.items():
            self.assertEqual(SHORTCUTS[name], kind)
        event = SimpleNamespace(
            user=SimpleNamespace(id=123), channel_id=77, response=AsyncMock(), data={}
        )
        event.response.launch_activity.return_value = SimpleNamespace(activity_id="i-1")
        event.data["name"] = "boredom"
        await tree.get_command("boredom", guild=guild).callback(event)
        menu = event.response.send_message.await_args.kwargs["view"]
        self.assertIsInstance(menu, Menu)
        self.assertEqual(
            [b.label for b in menu.children], [*TITLES.values(), "Archive"]
        )
        group.activity = Activity(group.arcade, 1, 13, "secret", "bot")
        tree.clear_commands(guild=guild)
        group.register(tree, guild)
        extra = {"wend": "trails", "crossclimb": "ladder", "pinpoint": "link"}
        for name, kind in {"boredom": None, **SHORTCUTS, **extra}.items():
            command = tree.get_command(name, guild=guild)
            self.assertEqual(command.parameters, [])
            event.data["name"] = name
            await command.callback(event)
            self.assertEqual(
                group.activity.pending[123][1:], ("i-1", "77", kind, False)
            )
        self.assertEqual(
            event.response.launch_activity.await_count, 1 + len(SHORTCUTS) + len(extra)
        )
        self.assertFalse(group.arcade.rounds)

    async def test_shortcut_while_discord_is_launching(self):
        from .activity import Session

        service = Activity(Arcade(Practice()), 1, 13, "", "")
        session = Session(123, "i-1", time.monotonic() + 60)
        with service.launching(123):
            request = asyncio.create_task(service.launch(session))
            await asyncio.sleep(0)
            self.assertFalse(request.done())
            service.remember(123, "i-1", 77, "five")
        self.assertEqual(json.loads((await request).text)["game"], "five")
        self.assertFalse(service.launches)
        service.remember(123, None, 78, "binary")
        self.assertEqual(json.loads((await service.launch(session)).text), {})
        service.remember(123, None, 77, "crowns")
        self.assertEqual(json.loads((await service.launch(session)).text)["game"], "crowns")
        self.assertEqual(json.loads((await service.launch(session)).text), {})

    async def test_wordle_chat_shortcut_opens_latest_board(self):
        group = Boredom(self.worker)
        event = SimpleNamespace(
            user=SimpleNamespace(id=123), response=AsyncMock(), edit_original_response=AsyncMock()
        )
        with patch("boredom.wordle.dates", return_value=["2021-06-19", "2021-06-20"]), patch(
            "boredom.wordle.archive.read", return_value=[("STARE",)]
        ):
            await group.launch(event, "five")
        panel = event.edit_original_response.await_args.kwargs["view"]
        self.assertIsInstance(panel, Panel)
        self.assertEqual(panel.game.request["day"], "2021-06-20")

    async def test_activity_failure_and_chat_menu(self):
        group = Boredom(self.worker)
        group.activity = Activity(group.arcade, 1, 13, "secret", "bot")
        response = AsyncMock()
        response.is_done = lambda: False
        event = SimpleNamespace(response=response, user=SimpleNamespace(id=123))

        def failure(code):
            return discord.HTTPException(
                SimpleNamespace(status=400, reason="Rejected"),
                {"code": code, "message": "Rejected"},
            )

        with self.assertLogs("discord.boredom", level="WARNING") as logs:
            for code in (10062, 40060):
                response.launch_activity.side_effect = failure(code)
                await group.launch(event, None)
            response.send_message.assert_not_awaited()
            response.launch_activity.side_effect = failure(50013)
            response.send_message.side_effect = failure(10062)
            await group.launch(event, None)
            self.assertIn("50013", " ".join(logs.output))
            response.send_message.assert_awaited_once()

        response.send_message.side_effect = None
        response.launch_activity.reset_mock()
        group.play_chat = AsyncMock()
        await group.menu.callback(group, event)
        menu = response.send_message.await_args.kwargs["view"]
        await menu.children[0].callback(event)
        choices = response.send_message.await_args.kwargs["view"]
        self.assertEqual([b.label for b in choices.children], ["Play today", "Archive"])
        await choices.children[0].callback(event)
        group.play_chat.assert_awaited_once_with(event, next(iter(TITLES)))
        response.launch_activity.assert_not_awaited()

    async def test_activity_sessions(self):
        # Fake only Discord OAuth and the remote score store. Exercise the
        # real HTTP boundaries and the exact engine the live Activity uses.
        service = Activity(Arcade(Practice()), 111, 13, "secret", "bot")
        app = web.Application()
        app.router.add_post("/api/{action}", service.api)
        service.remember(123, "i-1", 77, "binary")
        service.remember(456, "i-1", 77, "crowns")
        async with TestClient(TestServer(app)) as client:

            async def post(action, data, key="", status=200):
                response = await client.post(
                    "/api/" + action,
                    json=data,
                    headers={"Authorization": "Bearer " + key},
                )
                self.assertEqual(response.status, status)
                if status == 200:
                    return await response.json()

            await post("open", {"game": "crowns"}, status=401)
            first_ticket = ""
            for uid, kind in [(123, "binary"), (456, "crowns"), (789, None)]:
                service.discord = AsyncMock(
                    side_effect=[
                        {"access_token": "token"},
                        {"id": str(uid), "username": "user" + str(uid)},
                    ]
                )
                auth = await post(
                    "auth", {"code": "mock", "instance": "i-1", "user_id": 777}
                )
                ticket = auth["ticket"]
                self.assertEqual(service.sessions[ticket].uid, uid)
                self.assertEqual(auth.get("game"), kind)
                if kind is None:
                    await post("open", {"game": "crowns"}, ticket, 403)
                    service.discord = AsyncMock(
                        return_value={
                            "location": {"guild_id": "99"},
                            "instance_id": "i-1",
                            "users": ["789"],
                        }
                    )
                    await post("launch", {}, ticket, 403)
                    service.discord.return_value["location"]["guild_id"] = "13"
                    self.assertEqual(await post("launch", {}, ticket), {"game": None})
                    continue
                self.assertEqual(await post("launch", {}, ticket), {})
                state = await post("open", {"game": kind}, ticket)
                self.assertEqual(state["kind"], kind)
                self.assertTrue(
                    {
                        "seed",
                        "answer",
                        "solution",
                        "player_id",
                        "attempt_id",
                    }.isdisjoint(state)
                )
                active = service.arcade.rounds[uid, kind]
                self.assertEqual(active.game.day, state["day"])
                payload = {
                    "day": state["day"],
                    "game": kind,
                    "revision": state["revision"],
                    "move": solution(active.game),
                }
                if kind == "crowns":
                    await post("move", payload, first_ticket, 409)
                    self.assertFalse(active.game.done)
                else:
                    first_ticket = ticket
                state = await post("move", payload, ticket)
                self.assertEqual(state["outcome"], "won")
                self.assertTrue(state["saved"])
                await post("move", payload, ticket, 409)
            service.sessions[first_ticket].expires = 0
            await post("scores", {}, first_ticket, 401)

    async def test_activity_confirmation_before_scores(self):
        service = Activity(Arcade(Practice()), 111, 13, "secret", "bot")
        service.discord = AsyncMock(side_effect=[
            {"access_token": "token"}, {"id": "42", "username": "ada"},
            {"instance_id": "i", "users": ["42"], "location": {"guild_id": "13"}},
        ])
        with patch.object(service, "prewarm") as warm:
            response = await service.login({"code": "mock", "instance": "i"})
            session = service.sessions[json.loads(response.text)["ticket"]]
            warm.assert_not_called()
            await service.launch(session)
            warm.assert_called_once_with(42, "ada")

    async def test_activity_rechecks_expiry_after_wait(self):
        from .activity import Session

        service = Activity(Arcade(Practice()), 111, 13, "secret", "bot")
        session = Session(42, "i", time.monotonic() + 60)
        service.remember(42, "i", 77, "binary")
        with service.launching(42):
            launch = asyncio.create_task(service.launch(session))
            await asyncio.sleep(0)
            session.expires = 0
        with self.assertRaises(web.HTTPUnauthorized):
            await launch
        self.assertFalse(session.confirmed)

    async def test_activity_sign_in_budget(self):
        service = Activity(Arcade(Practice()), 111, 13, "secret", "bot")
        service.discord = AsyncMock(side_effect=web.HTTPUnauthorized())
        body = {"instance": "i", "code": "mock"}
        with patch("discord_bot.activity.time.monotonic", return_value=1000) as clock:
            for _ in range(30):
                with self.assertRaises(web.HTTPUnauthorized):
                    await service.login(body)
            with self.assertRaises(web.HTTPTooManyRequests):
                await service.login(body)
            self.assertEqual(service.discord.await_count, 30)
            clock.return_value += 0.5
            with self.assertRaises(web.HTTPUnauthorized):
                await service.login(body)

    async def test_activity_state_is_bounded(self):
        from . import activity
        from .activity import Session

        service = Activity(Arcade(Practice()), 111, 13, "secret", "bot")
        self.enterContext(
            patch.dict(activity.LIMITS, sessions=3, pending=3, invites=3)
        )
        clock = self.enterContext(patch("discord_bot.activity.time.monotonic"))
        clock.return_value = 1000.0
        for uid in range(5):
            clock.return_value += 1
            service.remember(uid, "i-1", 77, "binary")
        self.assertEqual(list(service.pending), [2, 3, 4])
        # Replacing an entry needs no room, so nobody else loses theirs.
        service.remember(3, "i-2", 77, "crowns")
        self.assertEqual(set(service.pending), {2, 3, 4})
        clock.return_value += 121
        service.remember(9, "i-1", 77, "binary")
        self.assertEqual(list(service.pending), [9])

        async def login(uid):
            clock.return_value += 1
            service.discord = AsyncMock(
                side_effect=[
                    {"access_token": "token"},
                    {"id": str(uid), "username": "user" + str(uid)},
                ]
            )
            reply = await service.login({"code": "mock", "instance": "i-1"})
            return json.loads(reply.text)["ticket"]

        with patch.object(service, "prewarm"):
            member = await login(1)
            service.sessions[member].confirmed = True
            strangers = [await login(uid) for uid in range(2, 8)]
            # Unconfirmed logins cannot push out a confirmed player.
            self.assertEqual(list(service.sessions), [member, *strangers[-2:]])
            for session in service.sessions.values():
                session.confirmed = True
            confirmed_before = list(service.sessions)
            # When every slot holds a confirmed player, an unconfirmed arrival
            # is declined instead of evicting an active player.
            with self.assertRaises(web.HTTPServiceUnavailable):
                await login(8)
            self.assertEqual(list(service.sessions), confirmed_before)
            # A player with a bot launch receipt is confirmed immediately and
            # can take the oldest confirmed slot.
            service.remember(10, "i-1", 77, "binary")
            matched = await login(10)
            self.assertTrue(service.sessions[matched].confirmed)
            self.assertEqual(list(service.sessions), [*confirmed_before[1:], matched])
            clock.return_value += 3600
            # Once confirmed sessions expire, a joining friend without a receipt
            # can sign in and then confirm via launch.
            only = await login(9)
            self.assertEqual(list(service.sessions), [only])
            service.discord = AsyncMock(
                return_value={
                    "instance_id": "i-1",
                    "users": ["9"],
                    "location": {"guild_id": "13", "channel_id": "77"},
                }
            )
            await service.launch(service.sessions[only])
            self.assertTrue(service.sessions[only].confirmed)

        round_ = SimpleNamespace(
            replay="r", revision=0, game=SimpleNamespace(kind="five"),
            request={"day": "2021-06-19", "room": ""},
        )
        service.__dict__["five"] = SimpleNamespace()
        service.arcade.rounds[1, "archive"] = round_
        body = {"game": "five", "day": "2021-06-19", "replay": "r", "revision": 0}
        with patch.object(service.arcade, "current", return_value=True):
            for channel in range(70, 75):
                clock.return_value += 1
                round_.request["room"] = str(channel)
                await service.play(1, "invite", body, channel=channel, instance="i-1")
        self.assertEqual(list(service.invites), [(c, "i-1") for c in (72, 73, 74)])
        self.assertIsInstance(service.sessions[only], Session)

    async def test_activity_security_headers_and_malformed_bodies(self):
        service = Activity(Arcade(Practice()), 111, 13, "secret", "bot")
        async with TestClient(TestServer(service.application())) as client:
            index = await client.get("/")
            page = await index.text()
            etag = {"If-None-Match": index.headers["ETag"]}
            script = page.split('src="./')[1].split('"')[0]
            replies = [
                index,
                await client.get("/", headers=etag),
                await client.get("/" + script),
                await client.get("/missing.js"),
                await client.post("/api/scores", json={}),
                await client.get("/api/scores"),
            ]
            self.assertEqual([r.status for r in replies], [200, 304, 200, 404, 401, 405])
            for reply in replies:
                self.assertEqual(reply.headers["X-Content-Type-Options"], "nosniff")
                self.assertEqual(reply.headers["Referrer-Policy"], "no-referrer")
                self.assertNotIn("Content-Security-Policy", reply.headers)
                policy = reply.headers["Content-Security-Policy-Report-Only"]
                self.assertIn("default-src 'self'", policy)
                self.assertIn("img-src 'self' data:", policy)
                self.assertIn("object-src 'none'", policy)
                self.assertIn("base-uri 'none'", policy)
                self.assertIn("form-action 'none'", policy)
                self.assertNotIn("unsafe", policy)
                # Discord embeds the page in its own frame.
                self.assertNotIn("frame-ancestors", policy)
                self.assertNotIn("X-Frame-Options", reply.headers)
            # default-src covers scripts and styles, so neither may be inline
            # or loaded from another origin.
            self.assertNotIn("<style", page)
            self.assertNotIn(" style=", page)
            for tag in page.split("<script")[1:]:
                attributes = tag.split(">")[0]
                self.assertTrue('src="./' in attributes or 'type="application/json"' in attributes)
            for tag in page.split("<link")[1:]:
                attributes = tag.split(">")[0]
                if "stylesheet" in attributes:
                    self.assertIn('href="./', attributes)

            # Session cache in Arcade is bounded by age and count.
            arcade = service.arcade
            with patch.object(arcade, "SESSION_CACHE_LIMIT", 3):
                for uid in range(5):
                    arcade._cache_session(uid, "2026-12-08", {"alias": f"u{uid}", "attempts": {}})
                self.assertEqual(len(arcade._sessions), 3)
                self.assertEqual([k[0] for k in arcade._sessions], [2, 3, 4])
                later = time.monotonic() + 301
                with patch("discord_bot.arcade.time.monotonic", return_value=later):
                    self.assertIsNone(arcade.cached_session(4, "2026-12-08"))
                    arcade._cache_session(5, "2026-12-08", {"attempts": {}})
                    self.assertEqual(list(arcade._sessions), [(5, "2026-12-08")])

            for body, status in [
                (b"{", 400), (b"null", 400), (b"[]", 400), (b'"text"', 400),
                (b"\xff\xfe", 400), (b"[" * 8000, 400), (b"9" * 8000, 400),
                (b" " * 8193, 413),
            ]:
                reply = await client.post(
                    "/api/auth", data=body, headers={"Content-Type": "application/json"}
                )
                self.assertEqual(reply.status, status, body[:20])

    async def test_activity_all_games(self):
        service = Activity(Arcade(Practice()), 1, 2, "secret", "bot")
        for kind in TITLES:
            state = json.loads((await service.play(77, "open", {"game": kind})).text)
            active = service.arcade.rounds[77, kind]
            self.assertFalse(state["outcome"])
            if kind == "patches":
                self.assertTrue(
                    all(
                        label[1] in {"square", "wide", "tall"}
                        for label in state["labels"].values()
                    )
                )
            for token in solution(active.game).split():
                data = {
                    "game": kind,
                    "day": state["day"],
                    "revision": state["revision"],
                    "move": token,
                }
                state = json.loads((await service.play(77, "move", data)).text)
            self.assertTrue(state["saved"])
            self.assertEqual(state["outcome"], "won")

    async def test_fusion_resume_and_conflict_restore_each_batched_undo(self):
        service = Activity(Arcade(Practice()), 1, 2, "secret", "bot")
        data = {"game": "fusion"}
        initial = json.loads((await service.play(77, "open", data)).text)
        self.assertEqual(initial["history"], [])
        data.update(day=initial["day"], revision=initial["revision"], move="A1:B1 B1:B2")
        merged = json.loads((await service.play(77, "move", data)).text)
        self.assertNotIn("history", merged)
        resumed = json.loads((await service.play(77, "open", data)).text)
        conflict = await service.play(77, "move", data)
        self.assertEqual(conflict.status, 409)
        self.assertEqual(json.loads(conflict.text)["history"], resumed["history"])
        self.assertEqual(len(resumed["history"]), 2)
        self.assertEqual(resumed["history"][0], initial["cells"])
        state = resumed
        for cells in reversed(resumed["history"]):
            data.update(revision=state["revision"], move="undo")
            state = json.loads((await service.play(77, "move", data)).text)
            self.assertEqual(state["cells"], cells)
        self.assertFalse(state["undo"])

    async def test_archive_chat_calendar_and_activity_share_unranked_board(self):
        day = "2026-12-04"
        service = Activity(Arcade(Practice()), 1, 2, "secret", "bot")
        daily = await service.arcade.open(42, "crowns")
        self.enterContext(
            patch.object(archive, "calendar_days", return_value={day: ["crowns"]})
        )
        service.arcade.worker.post = AsyncMock(
            side_effect=AssertionError("ranking request")
        )
        click = SimpleNamespace(
            type=discord.InteractionType.component,
            user=SimpleNamespace(id=42),
            response=AsyncMock(),
            edit_original_response=AsyncMock(),
        )
        await show_archive(click, service.arcade)
        choices = click.response.edit_message.await_args.kwargs["view"]
        await next(b for b in choices.children if b.label == "Queens").callback(click)
        calendar = click.response.edit_message.await_args.kwargs["view"]
        pick = next(b for b in calendar.children[5:] if not b.disabled)
        self.assertEqual(pick.label, "Fri 4")
        await pick.callback(click)
        panel = click.edit_original_response.await_args.kwargs["view"]
        self.assertIn("Unranked", panel.game.content())
        self.assertTrue(service.arcade.current(daily))
        payload = {
            "game": "crowns",
            "day": day,
            "revision": 0,
            "replay": panel.game.replay,
            "move": solution(panel.game.game),
        }
        result = json.loads((await service.play(42, "move", payload)).text)
        self.assertEqual(result["outcome"], "won")
        self.assertFalse(result["saved"])
        self.assertFalse(daily.game.done)
        self.assertNotIn("solution", result)
        await service.play(42, "replay", payload)
        with self.assertRaises(Unavailable):
            await service.play(42, "move", payload)
        with self.assertRaises(Unavailable):
            await service.play(43, "move", payload)
        self.assertTrue(service.arcade.current(daily))

    def test_active_play_clock(self):
        active = Round(123, Game("crowns", "abc"), "player", {"day": "2026-12-15"}, 0)
        with patch("discord_bot.arcade.time.monotonic", return_value=460) as now:
            self.assertEqual(active.active_ms(), 0)
            active.apply("A1=x")
            now.return_value += 5
            active.pause()
            now.return_value += 450
            self.assertEqual(active.active_ms(), 5000)
            active.apply("A2=x")
            now.return_value += 200
            self.assertEqual(active.active_ms(), 65000)
            active.apply("A3=x")
            now.return_value += 3
            self.assertEqual(active.active_ms(), 68000)

    async def test_one_drag_and_guess_only_scoring(self):
        service = Activity(Arcade(Practice()), 1, 2, "secret", "bot")
        for kind in ("circuit",):
            active = await service.arcade.open(123, kind)
            data = {"game": kind, "revision": 0, "day": active.request["day"]}
            with patch("discord_bot.arcade.time.monotonic", return_value=100) as now:
                await service.play(123, "begin", data)
                now.return_value += 7
                state = json.loads(
                    (
                        await service.play(
                            123, "move", data | {"move": solution(active.game)}
                        )
                    ).text
                )
            result = service.arcade.worker.attempts[kind]
            self.assertTrue(state["saved"])
            self.assertFalse(state["running"])
            self.assertEqual(result["elapsed_ms"], 7000)
        with self.assertRaises(Unavailable):
            await service.arcade.open(123, "five")

    async def test_wend_drag_replaces_taps_and_releases_incomplete_words(self):
        active = await Arcade(Practice()).open(1, "trails")
        game = active.game
        word, other = game.solution[:2]
        active.apply(square(other[0], game.n))
        self.assertEqual(game.path, other[:1])
        active.apply("trace " + square(word[0], game.n))
        self.assertEqual(game.path, [])
        self.assertEqual(game.found, [])
        active.apply(square(other[0], game.n))
        active.apply("trace " + " ".join(square(i, game.n) for i in word))
        self.assertEqual(game.found, [word])
        active.apply("undo")
        self.assertEqual(game.found, [])
        self.assertEqual(game.path, [])

    async def test_ladder_drag_inserts_but_two_taps_swap(self):
        service = Activity(Arcade(Practice()), 1, 2, "secret", "bot")
        puzzle = archive.BOARDS["2026-12-15"]["ladder"] | {"order": (2, 1, 4, 5, 3)}
        with patch.object(archive, "lookup", return_value=puzzle):
            active = await service.arcade.open(1, "ladder")
        game = active.game
        for word in ("SEAM", "SLAM", "BEAR", "BEAN", "SEAR"):
            active.apply(word)
        self.assertEqual(game.stage, "sort")
        active.apply("reorder 1 4")
        active.apply("reorder 2 7")
        self.assertEqual(game.order, [2, 1, 4, 5, 3])
        active.apply("reorder 2 5")
        self.assertEqual(game.order, [1, 4, 5, 2, 3])
        self.assertEqual(len(game.history), 1)
        active.apply("reorder 5 2")
        self.assertEqual(game.order, [2, 1, 4, 5, 3])
        active.apply("2 3")
        self.assertEqual(game.order, [1, 2, 4, 5, 3])
        payload = dict(game="ladder", revision=active.revision, day=active.request["day"])
        result = await service.play(1, "move", payload | {"move": "reorder 6 4"})
        state = json.loads(result.text)
        self.assertEqual(state["revision"], payload["revision"] + 1)
        self.assertEqual(state["stage"], "ends")
        self.assertEqual(game.order, [1, 2, 3, 4, 5])

    async def test_activity_only_dailies(self):
        service = Activity(Arcade(Practice()), 1, 2, "secret", "bot")
        self.assertEqual(len(DAILY), 9)
        for kind in ("trails", "link", "ladder"):
            self.assertNotIn(kind, TITLES)
            active = await service.arcade.open(1, kind)
            g = active.game
            if kind == "trails":
                commands = [
                    " ".join(square(i, g.n) for i in path) for path in g.solution
                ]
            elif kind == "ladder":
                commands = [g.rungs[i][0] for i in g.order]
                order = g.order.copy()
                for i, target in enumerate(g.middle):
                    if order in (g.middle, g.middle[::-1]):
                        break
                    j = order.index(target)
                    if j != i:
                        commands.append(f"{i + 2} {j + 2}")
                        order[i], order[j] = order[j], order[i]
                ends = [g.rungs[0][0], g.rungs[-1][0]]
                commands.extend(ends if order == g.middle else ends[::-1])
            else:
                commands = g.targets[:1]
            for move in commands:
                payload = {
                    "game": kind,
                    "day": active.request["day"],
                    "revision": active.revision,
                    "move": move,
                }
                await service.play(1, "move", payload)
            self.assertEqual(g.outcome, "won")
            self.assertTrue(active.saved)
            self.assertIs(active, await service.arcade.open(1, kind))

    async def test_preferences_and_archive_validation(self):
        service = Activity(Arcade(Practice()), 1, 2, "secret", "bot")
        active = await service.arcade.open(123, "sudoku")
        game = active.game
        pos = next(i for i in range(36) if i not in game.fixed)
        value = game.solution[pos]
        data = {
            "day": active.request["day"],
            "game": "sudoku",
            "revision": 0,
            "options": {"notes": True, "size": 9},
            "move": square(pos, 6) + "=" + str(value),
        }
        state = json.loads((await service.play(123, "move", data)).text)
        self.assertEqual(state["size"], 6)
        self.assertEqual(state["cells"][pos], 0)
        self.assertEqual(state["pencil"][str(pos)], [value])
        await service.play(123, "pause", data | {"revision": 1})
        self.assertIsNone(active.last_move)
        with self.assertRaises(Unavailable):
            await service.arcade.replay(123, "five", active.request["day"])
        for token in solution(game).split():
            active.apply(token, {"auto": False})
        self.assertFalse(game.done)
        active.apply("check", {"auto": False})
        self.assertEqual(game.outcome, "won")

    def test_discord_identity_is_guild_specific(self):
        with patch.dict(
            os.environ,
            BOREDOM_API_URL="http://localhost:8787",
            BOREDOM_API_SECRET="test",
            BOREDOM_IDENTITY_SECRET="identity",
            BOREDOM_SEED_SECRET="puzzles",
        ):
            other = Worker(None, 14)
        first = self.worker.player(456, "2026-12-15", "player")
        second = other.player(456, "2026-12-15", "player")
        self.assertNotEqual(first["player_id"], second["player_id"])
        self.assertNotEqual(first["scope"], second["scope"])
        self.assertEqual(
            first["player_id"],
            self.worker.player(456, "2026-12-16", "renamed")["player_id"],
        )

    async def test_recap_once_across_parallel_requests_and_restarts(self):
        from datetime import timedelta

        from .recap import Recaps

        day = (archive.today() - timedelta(days=1)).isoformat()
        users = [(123, "ada"), (234, "sam")]
        ids = [self.worker.player(uid, day, name)["player_id"] for uid, name in users]
        rows = [
            {
                "game": "crowns",
                "username": "ada",
                "player_id": ids[0],
                "rank": 1,
                "elapsed_ms": 41881,
                "guesses": None,
            },
            {
                "game": "five",
                "username": "ada",
                "player_id": ids[0],
                "rank": 1,
                "elapsed_ms": None,
                "guesses": 2,
            },
            {
                "game": "five",
                "username": "sam",
                "player_id": ids[1],
                "rank": 2,
                "elapsed_ms": None,
                "guesses": 3,
            },
        ]
        self.worker.post = AsyncMock(
            return_value={"wins": rows, "day": day, "streak": 3}
        )
        channel = SimpleNamespace(guild=SimpleNamespace(id=13), send=AsyncMock())
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "recaps.sqlite"
            recaps = Recaps(self.worker, 13, path)
            recaps.download = AsyncMock()
            for uid, name in users:
                recaps.remember(uid, name, None)
            view = PlayToday(Boredom(self.worker), 13)
            self.assertTrue(view.is_persistent())
            await recaps.announce(SimpleNamespace(guild=SimpleNamespace(id=14)), view)
            self.worker.post.assert_not_awaited()
            await asyncio.gather(*(recaps.announce(channel, view) for _ in range(4)))
            await recaps.close()
            restored = Recaps(self.worker, 13, path)
            await restored.announce(channel, view)
            await restored.close()
        self.worker.post.assert_awaited_once_with("recap", {"scope": self.worker.scope})
        channel.send.assert_awaited_once()
        message = channel.send.await_args.args[0]
        self.assertEqual(message.count("<@123>"), 1)
        self.assertEqual(message.count("<@234>"), 1)
        self.assertIn("00:41.881", message)
        self.assertIn("2/6", message)
        self.assertIn("3 days", message)
        args = channel.send.await_args.kwargs
        self.assertEqual(args["file"].filename, f"boredom-{day}.png")
        mentions = args["allowed_mentions"].to_dict()
        self.assertEqual(mentions["parse"], [])
        self.assertEqual(mentions["users"], [123, 234])

    async def test_empty_recap_and_safe_mentions(self):
        from datetime import timedelta

        from .recap import Recaps, summary

        day = (archive.today() - timedelta(days=1)).isoformat()
        self.worker.post = AsyncMock(return_value={"wins": [], "day": day, "streak": 0})
        channel = SimpleNamespace(guild=SimpleNamespace(id=13), send=AsyncMock())
        recaps = Recaps(self.worker, 13, ":memory:")
        await recaps.announce(channel, None)
        channel.send.assert_not_awaited()
        await recaps.close()
        rows = [
            {
                "game": "binary",
                "username": "example",
                "player_id": i,
                "rank": i + 1,
                "elapsed_ms": 2000,
            }
            for i in range(200)
        ]
        text, mentions = summary(
            {"wins": rows, "streak": 1},
            {i: 1000000000000000000 + i for i in range(200)},
        )
        self.assertLessEqual(len(text), 2000)
        self.assertLessEqual(len(mentions), 100)
        self.assertEqual(text.count("<@"), len(mentions))

    async def test_five_history_and_answer_visibility(self):
        from boredom import wordle

        from .activity import board

        with patch("boredom.wordle.archive.read", return_value=[("STARE",)]):
            game = wordle.game("2021-06-19", "abcd")
            self.assertEqual(game.record_number, 0)
            active = Round(1, game, "example", {"day": "2026-12-15"}, 0)
            self.assertNotIn("record", board(active))
            self.assertNotIn("STARE", json.dumps(board(active)))
            active.apply("STARE")
            self.assertEqual(board(active)["record"]["day"], "2021-06-19")
            self.assertIsNone(board(active)["elapsed"])
        with (
            patch("boredom.wordle.archive.read", return_value=[]),
            self.assertRaises(ValueError),
        ):
            wordle.game("2021-06-19", "abc")

    async def test_archive_friends_see_colours_only_and_first_attempt_survives(self):
        from .recap import Recaps

        recaps = Recaps(self.worker, 13, ":memory:")
        self.addAsyncCleanup(recaps.close)
        service = Activity(Arcade(self.worker), 1, 13, "", "", recaps)
        self.enterContext(
            patch("boredom.wordle.archive.read", return_value=[("STARE",)])
        )
        day = "2021-06-19"

        async def send(action, uid=11, room=77, **body):
            response = await service.play(
                uid, action, {"game": "five", "day": day, **body}, f"guest{uid}", room
            )
            return json.loads(response.text)

        async def move(state, word, **options):
            return await send(
                "move",
                replay=state["replay"],
                revision=state["revision"],
                move=word,
                options=options,
            )

        state = await send("replay")
        self.assertNotIn("STARE", str(state))
        state = await move(state, "ZZZZZ")
        self.assertFalse(state["guesses"])
        self.assertEqual((await send("history"))["history"], {})
        pending = asyncio.create_task(send("players", uid=12, since="0"))
        await asyncio.sleep(0)
        state = await move(state, "SLANT", hard=True)
        board = await asyncio.wait_for(pending, 1)
        self.assertEqual(
            board["players"],
            [
                {
                    "name": "guest11",
                    "me": False,
                    "hard": True,
                    "outcome": None,
                    "marks": "20201",
                }
            ],
        )
        self.assertNotIn("SLANT", str(board))
        self.assertNotIn("STARE", str(board))
        self.assertFalse((await send("players", uid=12, room=78))["players"])
        self.assertFalse((await send("players", uid=12, day="2021-06-20"))["players"])
        self.assertFalse((await send("history", uid=12))["history"])
        with self.assertRaises(Unavailable):
            await send(
                "move", room=78, replay=state["replay"], revision=1, move="STARE"
            )
        # A new Activity process can resume from the bot's private database.
        service = Activity(Arcade(self.worker), 1, 13, "", "", recaps)
        state = await send("replay", retry=True)
        self.assertEqual(state["guesses"][0][0], "SLANT")
        self.assertTrue(state["hard"])
        state = await move(state, "PRICE", hard=False)
        self.assertEqual(len(state["guesses"]), 1)
        state = await move(state, "STARE")
        self.assertEqual(state["outcome"], "won")
        self.assertFalse(state["saved"])  # No daily ranking or channel post.
        retry = await send("replay", retry=True)
        self.assertTrue(retry["practice"])
        self.assertEqual((await move(retry, "STARE"))["outcome"], "won")
        self.assertEqual((await send("history"))["history"][day], [2, "won"])
        self.assertEqual(len((await send("replay"))["guesses"]), 2)
        self.assertTrue((await send("players"))["players"][0]["me"])
        self.assertEqual((await send("replay", room=78))["guesses"], [])

    async def test_five_invites_are_scoped_to_verified_instance_and_channel(self):
        from .activity import Session

        service = Activity(Arcade(Practice()), 1, 13, "", "")
        self.addCleanup(service.five.db.close)
        self.enterContext(
            patch("boredom.wordle.archive.read", return_value=[("STARE",)])
        )
        body = {"game": "five", "day": "2021-06-19"}
        state = json.loads((await service.play(1, "replay", body, channel=77)).text)
        body.update(replay=state["replay"], revision=0)
        await service.play(1, "invite", body, channel=77, instance="a")

        async def join(instance, channel):
            service.discord = AsyncMock(
                return_value={
                    "location": {"guild_id": "13", "channel_id": str(channel)},
                    "users": ["2"],
                    "instance_id": instance,
                }
            )
            session = Session(2, instance, time.monotonic() + 60)
            return json.loads((await service.launch(session)).text)

        self.assertEqual(await join("a", 77), {"game": "five", "day": body["day"]})
        self.assertEqual(await join("a", 78), {"game": None})
        self.assertEqual(await join("b", 77), {"game": None})

    async def test_results_are_postgame_only(self):
        worker = Practice()
        service = Activity(Arcade(worker), 1, 13, "secret", "bot")
        daily = await service.arcade.open(10, "crowns")
        menu = json.loads((await service.play(10, "scores", {})).text)
        self.assertEqual(
            set(menu), {"alias", "attempts", "day", "pacific", "supplied", "confirmed"}
        )
        with self.assertRaises(web.HTTPForbidden):
            await service.play(10, "results", {"game": "crowns"})
        daily.apply(solution(daily.game))
        await daily.save(worker)
        with self.assertRaises(web.HTTPForbidden):
            await service.play(10, "results", {"game": "binary"})
        ranks = json.loads((await service.play(10, "results", {"game": "crowns"})).text)
        self.assertEqual(set(ranks), {"rows", "alias", "photos"})

    async def test_result_buttons_launch_the_matching_daily_for_the_clicker(self):
        from .recap import Recaps

        group = Boredom(self.worker)
        group.activity = Activity(group.arcade, 1, 13, "secret", "bot")
        recaps = Recaps(self.worker, 13, ":memory:")
        self.addAsyncCleanup(recaps.close)
        recaps.download = AsyncMock()
        click = SimpleNamespace(
            user=SimpleNamespace(id=456, name="fern", avatar=None),
            client=SimpleNamespace(recaps=recaps),
            channel_id=77,
            guild_id=13,
            response=AsyncMock(),
        )
        click.response.launch_activity.return_value = SimpleNamespace(activity_id="i-1")
        ids = set()
        for kind in (None, *DAILY):
            view = PlayToday(group, 13, kind)
            self.assertTrue(view.is_persistent())
            (button,) = view.children
            self.assertEqual(button.label, "Play now!")
            self.assertEqual(button.style, discord.ButtonStyle.primary)
            self.assertNotIn(button.custom_id, ids)
            ids.add(button.custom_id)
            await button.callback(click)
            self.assertEqual(
                group.activity.pending.pop(456)[1:], ("i-1", "77", kind, True)
            )
        click.guild_id = 14
        await button.callback(click)
        self.assertFalse(group.activity.pending)

    def test_daily_images_use_game_logos(self):
        from PIL import Image

        from .cards import result_card

        logos = set()
        icon = (74, 16, 130, 64)
        for kind in DAILY:
            with Image.open(result_card("fern", kind, 38928, True, None, 1234)) as card:
                self.assertEqual(card.size, (320, 80))
                for edge in ((0, 0, 8, 80), (312, 0, 320, 80)):
                    self.assertEqual(len(card.crop(edge).getcolors() or []), 1)
                # Allow for antialiasing when the supersampled text is reduced.
                title = card.crop((156, 10, 312, 36))
                self.assertGreater(title.convert("L").getextrema()[1], 220)
                score = card.crop((156, 38, 312, 70))
                self.assertGreater(score.getchannel("G").getextrema()[1], 220)
                logos.add(card.crop(icon).tobytes())
        self.assertEqual(len(logos), len(DAILY))

        def number_region(number):
            stream = result_card("fern", "trails", 38928, True, None, number)
            with Image.open(stream) as card:
                return card.crop((206, 10, 310, 36)).tobytes()

        self.assertNotEqual(number_region(189), number_region(190))
        with Image.open(result_card("fern", "link", 0, False, b"bad", 952)) as card:
            self.assertIn(card.crop(icon).tobytes(), logos)
            loss = card.crop((156, 38, 312, 70))
            self.assertGreater(loss.getchannel("R").getextrema()[1], 220)

    def test_daily_image_fits_photo_and_long_time(self):
        from io import BytesIO
        from PIL import Image

        from .cards import result_card

        photo = BytesIO()
        Image.new("RGB", (128, 128), "red").save(photo, "PNG")
        stream = result_card("fern", "ladder", 86_399_999, True, photo.getvalue(), 1234)
        with Image.open(stream) as card:
            self.assertEqual(card.getpixel((42, 40)), (255, 0, 0))
            self.assertEqual(card.getpixel((16, 14)), card.getpixel((0, 0)))
            self.assertEqual(len(card.crop((312, 0, 320, 80)).getcolors() or []), 1)

    async def test_daily_card_once_in_verified_channel_and_never_for_archives(self):
        from .recap import Recaps

        recaps = Recaps(self.worker, 13, ":memory:")
        self.addAsyncCleanup(recaps.close)
        channel = SimpleNamespace(guild=SimpleNamespace(id=13), send=AsyncMock())
        view = PlayToday(Boredom(self.worker), 13, "crowns")
        client = SimpleNamespace(
            get_channel=lambda cid: channel if cid == 77 else None,
            play_games={"crowns": view},
        )
        arcade = Arcade(Practice())
        arcade.publish = lambda active: recaps.publish_result(client, active)
        active = await arcade.open(123, "crowns")
        active.request["player_id"] = "test"
        await arcade.finish(active, 77)
        self.assertFalse(recaps.tasks)
        active.apply(solution(active.game))
        active.request["replay"] = "past"
        await arcade.finish(active, 77)
        self.assertFalse(recaps.tasks)
        del active.request["replay"]
        await arcade.finish(active, 77)
        await arcade.finish(active, 88)
        await asyncio.gather(*recaps.tasks)
        channel.send.assert_awaited_once()
        self.assertTrue(
            channel.send.await_args.args[0].startswith("<@123> solved **Queens #952**")
        )
        self.assertIs(channel.send.await_args.kwargs["view"], view)
        self.assertEqual(
            channel.send.await_args.kwargs["file"].filename, "daily-crowns.png"
        )
        allowed = channel.send.await_args.kwargs["allowed_mentions"].to_dict()
        self.assertEqual(allowed, {"users": [123], "parse": []})
        self.assertNotIn("<@", channel.send.await_args.kwargs["file"].description)
        self.assertIn("Queens #952", channel.send.await_args.kwargs["file"].description)
        channel.guild.id = 14
        await recaps.send_result(client, active)
        channel.send.assert_awaited_once()
        channel.guild.id = 13
        channel.send.side_effect = [
            discord.Forbidden(SimpleNamespace(status=403, reason="No files"), "Denied"),
            None,
        ]
        await recaps.send_result(client, active)
        self.assertNotIn("file", channel.send.await_args.kwargs)
        self.assertEqual(
            channel.send.await_args.kwargs["allowed_mentions"].to_dict(), allowed
        )
        self.assertTrue(channel.send.await_args.args[0].startswith("<@123> "))
        self.assertIs(channel.send.await_args.kwargs["view"], view)

    def test_comparison(self):
        data = {
            "day": "2026-12-15",
            "wins": [
                {
                    "game": "five",
                    "alias": "amber-ab12",
                    "elapsed_ms": None,
                    "guesses": 2,
                    "feedback": "1200022222",
                },
                {"game": "binary", "alias": "fern-bb22", "elapsed_ms": 1500},
            ],
        }
        result = comparison(data, ["amber-ab12", "fern-bb22"])
        self.assertIn("🟨🟩⬛⬛⬛", result)
        self.assertIn("00:01.500", result)
        with self.assertRaises(Unavailable):
            comparison(data, ["amber-ab12", "unknown"])

    async def test_prewarm_write_behind_start_inline_auth_and_results(self):
        worker = Practice()
        calls = []
        orig_post = worker.post

        async def traced(path, data):
            calls.append(path)
            if path == "attempts/finish":
                await orig_post(path, data)
                return {
                    "alias": "Practice",
                    "day": data["day"],
                    "attempts": dict(worker.attempts),
                    "boards": {
                        k: {
                            "top": (
                                [
                                    {
                                        "rank": 1,
                                        "alias": "Practice",
                                        "solved": 1,
                                        "elapsed_ms": data["elapsed_ms"],
                                        "guesses": None,
                                    }
                                ]
                                if k == data["game"]
                                else []
                            ),
                            "me": None,
                        }
                        for k in ("overall", *DAILY)
                    },
                }
            return await orig_post(path, data)

        worker.post = traced
        arcade = Arcade(worker)
        service = Activity(arcade, 111, 13, "secret", "bot")
        service.remember(123, "i-fast", 77, "crowns", ranked=True)
        service.prewarm(123, "ada", "crowns")
        await arcade.close()
        self.assertEqual(calls, ["session"])

        service.discord = AsyncMock(
            side_effect=[
                {"access_token": "tok"},
                {"id": "123", "username": "ada"},
            ]
        )
        app = service.application()
        async with TestClient(TestServer(app)) as client:
            # GET / returns gzipped HTML with embedded today availability and hashed immutable assets.
            home_res = await client.get("/", headers={"Accept-Encoding": "gzip"})
            self.assertEqual(home_res.status, 200)
            self.assertEqual(home_res.headers.get("Content-Encoding"), "gzip")
            self.assertIn("ETag", home_res.headers)
            html = await home_res.text()
            self.assertIn('id="today"', html)
            self.assertNotIn("Connecting…", html)
            not_mod = await client.get(
                "/", headers={"If-None-Match": home_res.headers["ETag"]}
            )
            self.assertEqual(not_mod.status, 304)

            import re as _re

            asset_match = _re.search(r'src="\./(app\.[0-9a-f]+\.js)"', html)
            self.assertIsNotNone(asset_match)
            js_res = await client.get(
                "/" + asset_match.group(1), headers={"Accept-Encoding": "gzip"}
            )
            self.assertEqual(js_res.status, 200)
            self.assertIn("immutable", js_res.headers.get("Cache-Control", ""))
            self.assertEqual(js_res.headers.get("Content-Encoding"), "gzip")

            # Single-round-trip /api/auth returns prewarmed scores AND opens the puzzle inline.
            auth_res = await client.post(
                "/api/auth",
                json={"code": "mock", "instance": "i-fast", "open": True},
                headers={"Accept-Encoding": "gzip"},
            )
            self.assertEqual(auth_res.status, 200)
            auth = await auth_res.json()
            self.assertEqual(auth["game"], "crowns")
            self.assertTrue(auth["ranked"])
            self.assertIn("scores", auth)
            self.assertEqual(auth["state"]["kind"], "crowns")
            # No extra Worker session call was made during /api/auth or inline open.
            self.assertEqual(calls.count("session"), 1)

            # Finishing returns server results inline without an extra /api/results round trip.
            active = arcade.rounds[123, "crowns"]
            move_res = await client.post(
                "/api/move",
                json={
                    "game": "crowns",
                    "day": auth["state"]["day"],
                    "revision": auth["state"]["revision"],
                    "move": solution(active.game),
                },
                headers={
                    "Authorization": "Bearer " + auth["ticket"],
                    "Accept-Encoding": "gzip",
                },
            )
            self.assertEqual(move_res.status, 200)
            finished = await move_res.json()
            self.assertEqual(finished["outcome"], "won")
            self.assertTrue(finished["saved"])
            self.assertEqual(finished["results"]["rows"][0]["alias"], "Practice")
            self.assertEqual(calls, ["session", "attempts/start", "attempts/finish"])

            # /api/calendar is served gzipped.
            cal_res = await client.post(
                "/api/calendar",
                json={},
                headers={
                    "Authorization": "Bearer " + auth["ticket"],
                    "Accept-Encoding": "gzip",
                },
            )
            self.assertEqual(cal_res.status, 200)
            self.assertEqual(cal_res.headers.get("Content-Encoding"), "gzip")
            self.assertIn("dates", await cal_res.json())
        await arcade.close()


if __name__ == "__main__":
    unittest.main()
