"""Offline bot tests. Run with python -m unittest discord_bot.check."""

import os
import time
import unittest
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import discord

from boredom.games import Game
from boredom.puzzles import square

from .__main__ import Boredom, Move, Panel
from .arcade import Round, Unavailable, Worker, comparison
from .boards import TITLES, yesterday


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
            {"play", "ssh", "compare", "ranks", "answers"},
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
