"""Offline bot tests. Run with python -m unittest discord_bot.check."""

import json
import os
import time
import unittest
from datetime import UTC, datetime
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
        with patch.dict(
            os.environ,
            BOREDOM_API_URL="http://localhost:8787",
            BOREDOM_API_SECRET="test",
            BOREDOM_IDENTITY_SECRET="identity",
            BOREDOM_SEED_SECRET="puzzles",
        ):
            self.worker = Worker(None)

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
            {"play", "ssh", "compare", "ranks", "answers", "archive"},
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
                    side_effect=[{"access_token": "token"}, {"id": str(uid)}]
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
        calendar = click.response.edit_message.await_args.kwargs["view"]
        pick = next(b for b in calendar.children[5:] if not b.disabled)
        self.assertEqual(pick.label, "Fri 4")
        await pick.callback(click)
        choices = click.response.edit_message.await_args.kwargs["view"]
        await choices.children[0].callback(click)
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

    def test_comparison(self):
        data = {
            "day": "2026-12-15",
            "wins": [
                {
                    "game": "five",
                    "alias": "amber-ab12",
                    "elapsed_ms": 8000,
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
