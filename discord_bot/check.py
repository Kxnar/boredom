"""Offline bot tests. Run with python -m unittest discord_bot.check."""

import asyncio
import json
import os
import tempfile
import time
import unittest
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import discord
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from boredom import archive
from boredom.games import Game
from boredom.puzzles import square

from .__main__ import SHORTCUTS, Boredom, Menu, Move, Panel, show_archive
from .activity import Activity
from .arcade import Arcade, Round, Unavailable, Worker, comparison
from .boards import TITLES, yesterday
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


class Games(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        # Unit tests use an invented answer and never need the real private database.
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

    def test_unlock_and_seed(self):
        self.assertEqual(
            self.worker.daily_seed("2026-12-15"), "013eb18ef2785acd78ecd579"
        )
        for kind in TITLES:
            self.assertIn(
                "unlock",
                yesterday(
                    kind,
                    datetime(2026, 1, 1, 0, 59, tzinfo=UTC),
                    self.worker.daily_seed,
                ),
            )
            answer = yesterday(
                kind, datetime(2026, 1, 1, 1, tzinfo=UTC), self.worker.daily_seed
            )
            self.assertIn("2025-12-31", answer)
            self.assertLess(len(answer), 2000)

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
        self.assertEqual(len(definitions[0]["options"][0]["choices"]), 7)

        async def respond(path, data):
            if path == "session":
                return {"alias": "amber-ab12", "attempts": {}}
            if path == "attempts/start":
                return data
            self.assertEqual(path, "attempts/finish")
            self.assertNotIn(game.game.answer, str(data))
            self.assertEqual(data["feedback"], "22222")
            return {}

        self.worker.post = AsyncMock(side_effect=respond)
        arcade = group.arcade
        game = await arcade.open(123, "five")
        self.assertIs(game, await arcade.open(123, "five"))
        panel = Panel(arcade, game)
        self.assertEqual([b.label for b in panel.children], ["Guess"])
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
        for name, kind in {"boredom": None, **SHORTCUTS}.items():
            command = tree.get_command(name, guild=guild)
            self.assertEqual(command.parameters, [])
            event.data["name"] = name
            await command.callback(event)
            self.assertEqual(group.activity.pending[123][1:], ("i-1", "77", kind))
        self.assertEqual(event.response.launch_activity.await_count, 1 + len(SHORTCUTS))
        self.assertFalse(group.arcade.rounds)

    async def test_activity_failure_and_chat_menu(self):
        group = Boredom(self.worker)
        group.activity = Activity(group.arcade, 1, 13, "secret", "bot")
        response = AsyncMock()
        response.is_done = lambda: False
        event = SimpleNamespace(response=response)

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
        service.remember(456, "i-1", 77, "five")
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

            await post("open", {"game": "five"}, status=401)
            first_ticket = ""
            for uid, kind in [(123, "binary"), (456, "five"), (789, None)]:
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
                    await post("open", {"game": "five"}, ticket, 403)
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
                self.assertNotIn(active.game.seed, json.dumps(state))
                payload = {
                    "day": state["day"],
                    "game": kind,
                    "revision": state["revision"],
                    "move": solution(active.game),
                }
                if kind == "five":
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

    async def test_archive_chat_calendar_and_activity_share_unranked_board(self):
        day = "2026-12-04"
        service = Activity(Arcade(Practice()), 1, 2, "secret", "bot")
        daily = await service.arcade.open(42, "crowns")
        self.enterContext(
            patch.object(archive, "calendar_days", return_value={day: ["crowns"]})
        )
        self.enterContext(patch.object(archive, "lookup", return_value=[1, 3, 0, 2]))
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
        await next(b for b in choices.children if b.label == "Crowns").callback(click)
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
        for kind in ("circuit", "five"):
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
            if kind == "five":
                self.assertIsNone(result["elapsed_ms"])
                self.assertIsNone(state["elapsed"])
                self.assertEqual(result["guesses"], 1)
                self.assertNotIn("points", active.content())
                self.assertNotIn("00:07", active.content())
            else:
                self.assertEqual(result["elapsed_ms"], 7000)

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

        from .__main__ import PlayToday
        from .arcade import utcnow
        from .recap import Recaps

        day = (utcnow().date() - timedelta(days=1)).isoformat()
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

        from .arcade import utcnow
        from .recap import Recaps, summary

        day = (utcnow().date() - timedelta(days=1)).isoformat()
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

    async def test_results_are_postgame_only(self):
        worker = Practice()
        service = Activity(Arcade(worker), 1, 13, "secret", "bot")
        daily = await service.arcade.open(10, "crowns")
        menu = json.loads((await service.play(10, "scores", {})).text)
        self.assertEqual(set(menu), {"alias", "attempts", "day"})
        with self.assertRaises(web.HTTPForbidden):
            await service.play(10, "results", {"game": "crowns"})
        daily.apply(solution(daily.game))
        await daily.save(worker)
        with self.assertRaises(web.HTTPForbidden):
            await service.play(10, "results", {"game": "five"})
        ranks = json.loads((await service.play(10, "results", {"game": "crowns"})).text)
        self.assertEqual(set(ranks), {"rows", "alias", "photos"})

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


if __name__ == "__main__":
    unittest.main()
