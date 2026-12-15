"""Run with python -m discord_bot. Only guild slash commands are enabled."""

import asyncio
import os
import re

import aiohttp
import discord
from discord import app_commands as commands

from .arcade import Arcade, Unavailable, Worker, comparison, rankings, utcnow
from .boards import TITLES, yesterday

GAMES = [commands.Choice(name=title, value=kind) for kind, title in TITLES.items()]
EXAMPLES = {
    "binary": "A1=1 B2=2",
    "sudoku": "A1=4 B3=2",
    "crowns": "A1 C4 E2",
    "patches": "A1:B3 C1:D2",
    "fusion": "A1:B1 B1:B2",
    "five": "SLANT",
    "circuit": "RDLU",
}


class Move(discord.ui.Modal, title="Your move"):
    def __init__(self, panel):
        super().__init__(timeout=300)
        self.panel = panel
        kind = panel.game.game.kind
        self.text = discord.ui.TextInput(
            label="Guess" if kind == "five" else "Moves",
            placeholder=EXAMPLES[kind],
            max_length=5 if kind == "five" else 160,
        )
        self.add_item(self.text)

    async def on_submit(self, interaction):
        await self.panel.play(interaction, self.text.value)


class Panel(discord.ui.View):
    def __init__(self, arcade, game):
        super().__init__(timeout=900)
        self.arcade = arcade
        self.game = game
        self.revision = game.revision
        if game.game.kind == "five":
            self.move.label = "Guess"
            self.remove_item(self.undo)
        if game.game.kind == "circuit":
            for arrow, direction in zip("↑↓←→", "UDLR"):
                button = discord.ui.Button(label=arrow, row=1)

                async def step(interaction, d=direction):
                    await self.play(interaction, d)

                button.callback = step
                self.add_item(button)

    @discord.ui.button(label="Move", style=discord.ButtonStyle.primary)
    async def move(self, interaction, button):
        await interaction.response.send_modal(Move(self))

    @discord.ui.button(label="Undo")
    async def undo(self, interaction, button):
        await self.play(interaction, "undo")

    async def play(self, interaction, text):
        game = self.game
        if (
            interaction.user.id != game.user_id
            or game.revision != self.revision
            or not self.arcade.current(game)
            or game.game.done
        ):
            await interaction.response.send_message(
                "Board expired or superseded. Reopen /boredom play.", ephemeral=True
            )
            return
        game.apply(text)
        self.stop()
        await interaction.response.defer()
        try:
            await game.save(self.arcade.worker)
        except Unavailable:
            pass  # The final board offers a retry using the original result.
        await interaction.edit_original_response(
            content=game.content(),
            view=None if game.game.done else Panel(self.arcade, game),
        )


class Boredom(commands.Group, name="boredom", description="Daily puzzles"):
    def __init__(self, worker):
        super().__init__()
        self.worker = worker
        self.arcade = Arcade(worker)

    async def on_error(self, interaction, error):
        cause = getattr(error, "original", error)
        if not isinstance(cause, Unavailable):
            print("Command failed:", type(cause).__name__, flush=True)
        message = (
            str(cause)
            if isinstance(cause, Unavailable)
            else "Could not load this game. Please retry."
        )
        if interaction.response.is_done():
            await interaction.edit_original_response(content=message)
        else:
            await interaction.response.send_message(message, ephemeral=True)

    async def session(self, user):
        return await self.worker.post(
            "session", self.worker.player(user.id, utcnow().date().isoformat())
        )

    @commands.command(
        description="Start or resume a private daily puzzle. One ranked attempt, one hour."
    )
    @commands.describe(game="Which of the seven daily puzzles to play")
    @commands.choices(game=GAMES)
    async def play(self, interaction: discord.Interaction, game: commands.Choice[str]):
        await interaction.response.defer(ephemeral=True)
        active = await self.arcade.open(interaction.user.id, game.value)
        await interaction.edit_original_response(
            content=active.content(),
            view=None if active.game.done else Panel(self.arcade, active),
        )

    @commands.command(
        description="Get the terminal command and your Discord player alias"
    )
    async def ssh(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        snap = await self.session(interaction.user)
        if snap["ssh_command"].endswith((" localhost", " 127.0.0.1")):
            await interaction.edit_original_response(
                content=(
                    f"Your Discord alias is `{snap['alias']}`. The SSH server is local to the host. "
                    "Use /boredom play here in Discord."
                )
            )
            return
        await interaction.edit_original_response(
            content=(
                f"Run `{snap['ssh_command']}` in your terminal with an SSH key.\n"
                f"Your Discord alias is `{snap['alias']}`. SSH keys have their own aliases.\n"
                f"Use /boredom compare with either pair of aliases. <{self.worker.url}/>"
            )
        )

    @commands.command(description="Show today's top ten in this channel")
    @commands.describe(game="Choose a puzzle or leave blank for overall ranks")
    @commands.choices(game=GAMES)
    async def ranks(
        self, interaction: discord.Interaction, game: commands.Choice[str] | None = None
    ):
        await interaction.response.defer()
        snap = await self.session(interaction.user)
        await interaction.edit_original_response(
            content=rankings(snap, game.value if game else "overall")
        )

    @commands.command(
        description="Compare today's wins and Five colours in this channel"
    )
    @commands.describe(
        friend="Their SSH or Discord player alias",
        player="Your alias (defaults to your Discord player)",
    )
    async def compare(
        self, interaction: discord.Interaction, friend: str, player: str | None = None
    ):
        await interaction.response.defer()
        mine = player or (await self.session(interaction.user))["alias"]
        aliases = [mine.lower().strip(), friend.lower().strip()]
        if aliases[0] == aliases[1] or not all(
            re.fullmatch("[a-z]+-[a-f0-9]{4,62}", a) for a in aliases
        ):
            raise Unavailable(
                "Use two different dashboard aliases. /boredom ssh shows your Discord alias."
            )
        data = await self.worker.post(
            "compare", {"first": aliases[0], "second": aliases[1]}
        )
        await interaction.edit_original_response(content=comparison(data, aliases))

    @commands.command(
        description="Privately reveal yesterday's solution after 01:00 UTC"
    )
    @commands.describe(game="Which solution to reveal")
    @commands.choices(game=GAMES)
    async def answers(
        self, interaction: discord.Interaction, game: commands.Choice[str]
    ):
        await interaction.response.defer(ephemeral=True)
        answer = await asyncio.to_thread(
            yesterday, game.value, utcnow(), self.worker.daily_seed
        )
        await interaction.edit_original_response(content=answer)


class Client(discord.Client):
    async def setup_hook(self):
        self.web = aiohttp.ClientSession()
        group = Boredom(Worker(self.web))
        guild = discord.Object(id=int(os.environ["DISCORD_GUILD_ID"]))
        tree = commands.CommandTree(self)
        tree.add_command(group, guild=guild)
        await tree.sync(guild=guild)

    async def close(self):
        if hasattr(self, "web"):
            await self.web.close()
        await super().close()


if __name__ == "__main__":
    Client(
        intents=discord.Intents.none(), allowed_mentions=discord.AllowedMentions.none()
    ).run(os.environ["DISCORD_BOT_TOKEN"])
