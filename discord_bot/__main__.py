"""Run with python -m discord_bot. Only guild slash commands are enabled."""

import asyncio
import calendar
import os
import re
from datetime import date

import aiohttp
import discord
from discord import app_commands as commands

from boredom import archive
from boredom.games import ALIASES
from boredom.remix import WORDS

from .activity import Activity
from .arcade import Arcade, Unavailable, Worker, comparison, rankings, utcnow
from .boards import TITLES, yesterday

GAMES = [commands.Choice(name=title, value=kind) for kind, title in TITLES.items()]
# Discord command names cannot contain spaces or "+". Keep the CLI names
# and aliases, then add the legal spellings of the display names.
SHORTCUTS = {
    **{kind: kind for kind in TITLES},
    **{name: kind for name, kind in ALIASES.items() if kind in TITLES},
    "binairoplus": "binary",
    "binairo-plus": "binary",
    "mini-sudoku": "sudoku",
    "sum-break": "fusion",
}
EXAMPLES = {
    "link": "E",
    "trails": "A1 B1 B2",
    "ladder": "COOL",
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
            label="Guess" if kind == "five" or kind in WORDS else "Moves",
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
        if game.game.typing:
            self.move.label = "Guess"
            self.remove_item(self.undo)
        if game.replay:
            button = discord.ui.Button(label="Calendar")
            button.callback = self.calendar
            self.add_item(button)
            if game.game.done:
                self.remove_item(self.move)
                self.remove_item(self.undo)
                return
        if game.game.kind == "circuit":
            for arrow, direction in zip("↑↓←→", "UDLR"):
                button = discord.ui.Button(label=arrow, row=1)

                async def step(interaction, d=direction):
                    await self.play(interaction, d)

                button.callback = step
                self.add_item(button)

    async def calendar(self, interaction):
        day = self.game.request["day"]
        await show_archive(interaction, self.arcade, day[:7], int(day[-2:]) > 16)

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
                "Board expired or superseded. Reopen /arcade "
                + ("archive." if game.replay else "play."),
                ephemeral=True,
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
            view=None
            if game.game.done and not game.replay
            else Panel(self.arcade, game),
        )


async def show_archive(interaction, arcade, month=None, half=None):
    days = await asyncio.to_thread(archive.calendar_days)
    months = sorted({stamp[:7] for stamp in days})
    if not months:
        await interaction.response.send_message(
            "No past puzzles stored yet.", ephemeral=True
        )
        return
    month = month if month in months else months[-1]
    index = months.index(month)
    first = date.fromisoformat(month + "-01")
    view = discord.ui.View(timeout=900)

    # A Discord view fits five rows of five buttons. Show 16 dates at
    # a time, keeping the entire month's weekday grid in the message.
    last = calendar.monthrange(first.year, first.month)[1]
    if half is None:
        half = int(max(d for d in days if d.startswith(month))[-2:]) > 16
    for label, step in (
        ("− Year", -12),
        ("‹ Mo", -1),
        ("1–16" if half else f"17–{last}", 0),
        ("Mo ›", 1),
        ("+ Year", 12),
    ):
        target = max(0, min(len(months) - 1, index + step))
        button = discord.ui.Button(
            label=label, disabled=step != 0 and target == index, row=0
        )

        async def turn(click, dest=months[target]):
            await show_archive(click, arcade, dest, not half if dest == month else None)

        button.callback = turn
        view.add_item(button)

    async def choose(click, stamp):
        picker = discord.ui.View(timeout=900)
        for kind in archive.TITLES:
            if kind not in days[stamp]:
                continue
            button = discord.ui.Button(
                label=archive.TITLES[kind], row=len(picker.children) // 3
            )

            async def play(event, key=kind):
                await event.response.defer()
                try:
                    active = await arcade.replay(event.user.id, key, stamp)
                except Unavailable as exc:
                    await event.edit_original_response(content=str(exc), view=None)
                    return
                await event.edit_original_response(
                    content=active.content(), view=Panel(arcade, active)
                )

            button.callback = play
            picker.add_item(button)
        back = discord.ui.Button(label="Calendar", row=3)

        async def calendar_back(event):
            await show_archive(event, arcade, month, half)

        back.callback = calendar_back
        picker.add_item(back)
        await click.response.edit_message(
            content=f"**{stamp} PT** · Choose an unranked remix", view=picker
        )

    for i, number in enumerate(range(17, last + 1) if half else range(1, 17)):
        day = first.replace(day=number)
        stamp = day.isoformat()
        button = discord.ui.Button(
            label=f"{day:%a} {number}",
            disabled=stamp not in days,
            row=1 + i // 4,
        )

        async def select_day(event, selected=stamp):
            await choose(event, selected)

        button.callback = select_day
        view.add_item(button)
    lines = ["Mo Tu We Th Fr Sa Su"]
    for week in calendar.monthcalendar(first.year, first.month):
        lines.append(
            " ".join(
                "  " if not d else f"{d:2}" if f"{month}-{d:02}" in days else " ·"
                for d in week
            )
        )
    table = "\n".join(lines)
    content = f"**{first:%B %Y} · Puzzle archive**\n```\n{table}\n```\nUnranked remixes · Daily answers with new clues · Pacific dates"
    if interaction.type == discord.InteractionType.component:
        await interaction.response.edit_message(content=content, view=view)
    else:
        await interaction.response.send_message(content, view=view, ephemeral=True)


class Menu(discord.ui.View):
    """A private one-tap picker when the embedded app isn't configured."""

    def __init__(self, group):
        super().__init__(timeout=900)
        history_button = discord.ui.Button(
            label="Archive", style=discord.ButtonStyle.primary, row=2
        )

        async def history(interaction):
            await show_archive(interaction, group.arcade)

        history_button.callback = history
        for index, (kind, title) in enumerate(TITLES.items()):
            button = discord.ui.Button(label=title, row=index // 3)

            async def choose(interaction, game=kind):
                await group.launch(interaction, game)

            button.callback = choose
            self.add_item(button)
        self.add_item(history_button)


class Boredom(commands.Group, name="arcade", description="Daily puzzle tools"):
    def __init__(self, worker):
        super().__init__()
        self.worker = worker
        self.arcade = Arcade(worker)
        self.activity = None

    def register(self, tree, guild):
        tree.add_command(self, guild=guild)

        async def shortcut(interaction: discord.Interaction):
            await self.launch(interaction, SHORTCUTS.get(interaction.data["name"]))

        for name, kind in {"boredom": None, **SHORTCUTS}.items():
            title = (
                f"Play today's {TITLES[kind]} in boredom"
                if kind
                else "Open the boredom puzzle menu"
            )
            tree.add_command(
                commands.Command(name=name, description=title, callback=shortcut),
                guild=guild,
            )

    async def launch(self, interaction, kind):
        try:
            if self.activity:
                # This must be the initial response. Don't wait on D1 or
                # start the user's timer before the Activity connects.
                try:
                    result = await interaction.response.launch_activity()
                except discord.HTTPException:
                    if interaction.response.is_done():
                        raise
                else:
                    instance = result.activity_id or getattr(
                        result.resource, "id", None
                    )
                    self.activity.remember(
                        interaction.user.id, instance, interaction.channel_id, kind
                    )
                    return
            if kind is None:
                await interaction.response.send_message(
                    "**boredom** · Pick a daily puzzle\nOne ranked attempt per game. Your hour starts when you open it.",
                    view=Menu(self),
                    ephemeral=True,
                )
            else:
                await self.play_chat(interaction, kind)
        except Unavailable as error:
            await self.on_error(interaction, error)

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
        await self.play_chat(interaction, game.value)

    async def play_chat(self, interaction, kind):
        await interaction.response.defer(ephemeral=True)
        active = await self.arcade.open(interaction.user.id, kind)
        await interaction.edit_original_response(
            content=active.content(),
            view=None if active.game.done else Panel(self.arcade, active),
        )

    @commands.command(description="Browse unranked puzzle remixes by date")
    async def archive(self, interaction: discord.Interaction):
        await show_archive(interaction, self.arcade)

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
                    "Use /boredom here in Discord."
                )
            )
            return
        await interaction.edit_original_response(
            content=(
                f"Run `{snap['ssh_command']}` in your terminal with an SSH key.\n"
                f"Your Discord alias is `{snap['alias']}`. SSH keys have their own aliases.\n"
                f"Use /arcade compare with either pair of aliases. <{self.worker.url}/>"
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
                "Use two different dashboard aliases. /arcade ssh shows your Discord alias."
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
        self.runner = None
        if secret := os.environ.get("DISCORD_CLIENT_SECRET"):
            group.activity = Activity(
                group.arcade,
                self.application_id,
                guild.id,
                secret,
                os.environ["DISCORD_BOT_TOKEN"],
            )
            self.runner = await group.activity.listen()
        group.register(tree, guild)
        await tree.sync(guild=guild)

    async def close(self):
        if getattr(self, "runner", None):
            await self.runner.cleanup()
        if hasattr(self, "web"):
            await self.web.close()
        await super().close()


if __name__ == "__main__":
    Client(
        intents=discord.Intents.none(), allowed_mentions=discord.AllowedMentions.none()
    ).run(os.environ["DISCORD_BOT_TOKEN"])
