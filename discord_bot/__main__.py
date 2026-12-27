"""Run with python -m discord_bot. Only guild slash commands are enabled."""

import asyncio
import calendar
import logging
import os
import re
from datetime import date
from importlib.resources import files

import aiohttp
import discord
from discord import app_commands as commands

from boredom import archive, wordle, word_pins
from boredom.games import ALIASES
from boredom.remix import WORDS

from .activity import Activity
from .arcade import (
    Arcade,
    Unavailable,
    Worker,
    comparison,
    rankings,
)
from .boards import DAILY, DISPLAY, TITLES, yesterday
from .recap import Recaps

# The release builder imports this entry point from the staged directory
# before activation. Validate the actual copies that the bot will use.
word_pins.verify(files("boredom").joinpath("data"))

log = logging.getLogger("discord.boredom")

GAMES = [commands.Choice(name=title, value=kind) for kind, title in TITLES.items()]
# Discord command names cannot contain spaces or "+". Keep the CLI names
# and aliases, then add the legal spellings of the display names.
SHORTCUTS = {
    **{kind: kind for kind in TITLES},
    **{name: kind for name, kind in ALIASES.items() if kind in TITLES},
    "wordle": "five",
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
        await show_archive(
            interaction, self.arcade, self.game.game.kind, day[:7], int(day[-2:]) > 16
        )

    @discord.ui.button(label="Move", style=discord.ButtonStyle.primary)
    async def move(self, interaction, button):
        if self.arcade.current(self.game) and self.game.revision == self.revision:
            self.game.touch()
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
            await self.arcade.finish(game, getattr(interaction, "channel_id", None))
        except Unavailable:
            pass  # The final board offers a retry using the original result.
        await interaction.edit_original_response(
            content=game.content(),
            view=None
            if game.game.done and not game.replay
            else Panel(self.arcade, game),
        )


async def show_archive(interaction, arcade, kind=None, month=None, half=None):
    arcade.leave_board(interaction.user.id)
    if kind is None:
        picker = discord.ui.View(timeout=900)
        for key, title in (TITLES | {"five": "Wordle"}).items():
            button = discord.ui.Button(label=title, row=len(picker.children) // 3)

            async def pick(click, selected=key):
                await show_archive(click, arcade, selected)

            button.callback = pick
            picker.add_item(button)
        message = "**Archive** · Choose a game to see its calendar."
        if interaction.type == discord.InteractionType.component:
            await interaction.response.edit_message(content=message, view=picker)
        else:
            await interaction.response.send_message(
                message, view=picker, ephemeral=True
            )
        return
    if kind == "five":
        days = await asyncio.to_thread(wordle.dates)
    else:
        entries = await asyncio.to_thread(archive.calendar_days)
        today = archive.today().isoformat()
        days = [day for day, games in entries.items() if day < today and kind in games]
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
            await show_archive(
                click, arcade, kind, dest, not half if dest == month else None
            )

        button.callback = turn
        view.add_item(button)

    async def choose(click, stamp):
        await click.response.defer()
        try:
            active = await arcade.replay(click.user.id, kind, stamp)
        except Unavailable as exc:
            await click.edit_original_response(content=str(exc), view=None)
            return
        await click.edit_original_response(
            content=active.content(), view=Panel(arcade, active)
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
    title = DISPLAY[kind]
    content = (
        f"**{title} · {first:%B %Y}**\n```\n{table}\n```\nUnranked · Choose a date"
    )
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
                view = discord.ui.View(timeout=900)
                daily = discord.ui.Button(
                    label="Play today", style=discord.ButtonStyle.primary
                )
                past = discord.ui.Button(label="Archive")

                async def play(click):
                    try:
                        await group.play_chat(click, game)
                    except Unavailable as error:
                        await group.on_error(click, error)

                async def browse(click):
                    await show_archive(click, group.arcade, game)

                daily.callback = play
                past.callback = browse
                view.add_item(daily).add_item(past)
                await interaction.response.send_message(
                    content=f"**{TITLES[game]}**", view=view, ephemeral=True
                )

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
            await self.launch(interaction, shortcuts.get(interaction.data["name"]))

        shortcuts = {"boredom": None, **SHORTCUTS}
        if self.activity:
            shortcuts.update(wend="trails", crossclimb="ladder", pinpoint="link")
        for name, kind in shortcuts.items():
            title = (
                "Play a past Wordle puzzle"
                if kind == "five"
                else f"Play today's {DISPLAY[kind]} in boredom"
                if kind
                else "Open the boredom puzzle menu"
            )
            tree.add_command(
                commands.Command(name=name, description=title, callback=shortcut),
                guild=guild,
            )

    async def launch(self, interaction, kind, *, ranked=False):
        try:
            if self.activity:
                # This must be the initial response. Don't wait on D1 or
                # start the user's timer before the Activity connects.
                try:
                    with self.activity.launching(interaction.user.id):
                        result = await interaction.response.launch_activity()
                        instance = result.activity_id or getattr(result.resource, "id", None)
                        self.activity.remember(
                            interaction.user.id, instance, interaction.channel_id, kind, ranked
                        )
                except discord.HTTPException as error:
                    # Discord can consume the interaction even on a failed launch.
                    log.warning(
                        "Activity launch failed (HTTP %s, Discord %s). "
                        "Check Activities and channel permissions or use /arcade menu.",
                        error.status,
                        error.code,
                    )
                    if error.code in (10062, 40060) or interaction.response.is_done():
                        return
                else:
                    self.activity.prewarm(
                        interaction.user.id, getattr(interaction.user, "name", None), kind
                    )
                    return
            if kind == "five":
                await interaction.response.defer(ephemeral=True)
                days = await asyncio.to_thread(wordle.dates)
                if not days:
                    raise Unavailable("No past puzzles stored yet.")
                active = await self.arcade.replay(interaction.user.id, kind, days[-1])
                await interaction.edit_original_response(
                    content=active.content(), view=Panel(self.arcade, active)
                )
            elif kind in DAILY and kind not in TITLES:
                await interaction.response.send_message(
                    "This game needs the Discord Activity.", ephemeral=True
                )
            elif kind is None:
                await self.send_menu(interaction)
            else:
                await self.play_chat(interaction, kind)
        except discord.HTTPException as error:
            if error.code not in (10062, 40060):
                raise
            log.warning(
                "Interaction unavailable (Discord %s). Retry with /arcade menu.",
                error.code,
            )
        except Unavailable as error:
            await self.on_error(interaction, error)

    async def send_menu(self, interaction):
        if hasattr(interaction, "user"):
            self.arcade.leave_board(interaction.user.id)
        await interaction.response.send_message(
            "**boredom** · Pick a daily puzzle\nOne ranked attempt per game. Timing starts on your first move. Wordle is in the archive.",
            view=Menu(self),
            ephemeral=True,
        )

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
            "session",
            self.worker.player(user.id, archive.today().isoformat(), user.name),
        )

    @commands.command(
        description="Start or resume a private daily puzzle. One ranked attempt per Pacific day."
    )
    @commands.describe(game="Which of the daily puzzles to play")
    @commands.choices(game=GAMES)
    async def play(self, interaction: discord.Interaction, game: commands.Choice[str]):
        await self.play_chat(interaction, game.value)

    async def play_chat(self, interaction, kind):
        await interaction.response.defer(ephemeral=True)
        active = await self.arcade.open(
            interaction.user.id, kind, interaction.user.name
        )
        await interaction.edit_original_response(
            content=active.content(),
            view=None if active.game.done else Panel(self.arcade, active),
        )

    @commands.command(
        description="Open the private puzzle menu in chat without launching an Activity"
    )
    async def menu(self, interaction: discord.Interaction):
        await self.send_menu(interaction)

    @commands.command(description="Browse unranked puzzles by date")
    async def archive(self, interaction: discord.Interaction):
        await show_archive(interaction, self.arcade)

    @commands.command(description="Get the terminal command and your Discord username")
    async def ssh(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        snap = await self.session(interaction.user)
        if snap["ssh_command"].endswith((" localhost", " 127.0.0.1")):
            await interaction.edit_original_response(
                content=(
                    f"Your Discord username is `{snap['alias']}`. The SSH server is local to the host. "
                    "Use /boredom here in Discord."
                )
            )
            return
        await interaction.edit_original_response(
            content=(
                f"Run `{snap['ssh_command']}` in your terminal with an SSH key.\n"
                f"Your Discord username is `{snap['alias']}`. SSH rankings are separate.\n"
                f"Use /arcade compare with Discord usernames."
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

    @commands.command(description="Compare today's wins in this channel")
    @commands.describe(
        friend="Their Discord username",
        player="Another Discord username (defaults to you)",
    )
    async def compare(
        self, interaction: discord.Interaction, friend: str, player: str | None = None
    ):
        await interaction.response.defer()
        await self.session(interaction.user)
        mine = player or interaction.user.name
        aliases = [name.lower().strip().removeprefix("@") for name in (mine, friend)]
        if aliases[0] == aliases[1] or not all(
            re.fullmatch("[a-z0-9_.]{1,32}", a) for a in aliases
        ):
            raise Unavailable("Use two different Discord usernames from this server.")
        data = await self.worker.post(
            "compare",
            {"first": aliases[0], "second": aliases[1], "scope": self.worker.scope},
        )
        await interaction.edit_original_response(content=comparison(data, aliases))

    @commands.command(
        description="Privately reveal yesterday's solution after midnight Pacific"
    )
    @commands.describe(game="Which solution to reveal")
    @commands.choices(game=GAMES)
    async def answers(
        self, interaction: discord.Interaction, game: commands.Choice[str]
    ):
        await interaction.response.defer(ephemeral=True)
        answer = await asyncio.to_thread(
            yesterday, game.value, archive.today()
        )
        await interaction.edit_original_response(content=answer)


class PlayToday(discord.ui.View):
    def __init__(self, group, guild_id, kind=None):
        super().__init__(timeout=None)
        self.group = group
        self.guild_id = guild_id
        self.kind = kind
        if kind:
            self.play.custom_id = f"boredom:play-today:{kind}"

    @discord.ui.button(
        label="Play now!",
        style=discord.ButtonStyle.primary,
        custom_id="boredom:play-today",
    )
    async def play(self, interaction, button):
        if interaction.guild_id != self.guild_id:
            return
        await self.group.launch(interaction, self.kind, ranked=True)
        user = interaction.user
        interaction.client.recaps.remember(
            user.id, user.name, user.avatar.key if user.avatar else None
        )


class Client(discord.Client):
    async def setup_hook(self):
        self.web = aiohttp.ClientSession()
        group = Boredom(Worker(self.web, os.environ["DISCORD_GUILD_ID"]))
        self.arcade = group.arcade
        guild = discord.Object(id=int(os.environ["DISCORD_GUILD_ID"]))
        tree = commands.CommandTree(self)
        self.recaps = Recaps(group.worker, guild.id)
        group.arcade.publish = lambda active: self.recaps.publish_result(self, active)
        self.play_today = PlayToday(group, guild.id)
        self.add_view(self.play_today)
        self.play_games = {kind: PlayToday(group, guild.id, kind) for kind in DAILY}
        for view in self.play_games.values():
            self.add_view(view)
        self.runner = None
        if secret := os.environ.get("DISCORD_CLIENT_SECRET"):
            group.activity = Activity(
                group.arcade,
                self.application_id,
                guild.id,
                secret,
                os.environ["DISCORD_BOT_TOKEN"],
                self.recaps,
            )
            group.activity.prewarm()
            self.runner = await group.activity.listen()
        group.register(tree, guild)
        await tree.sync(guild=guild)

    async def on_app_command_completion(self, interaction, command):
        if interaction.guild_id != self.recaps.guild:
            return
        user = interaction.user
        self.recaps.remember(
            user.id, user.name, user.avatar.key if user.avatar else None
        )
        await self.recaps.announce(interaction.channel, self.play_today)

    async def close(self):
        if getattr(self, "runner", None):
            await self.runner.cleanup()
        if hasattr(self, "arcade"):
            await self.arcade.close()
        if hasattr(self, "recaps"):
            await self.recaps.close()
        if hasattr(self, "web"):
            await self.web.close()
        await super().close()


if __name__ == "__main__":
    Client(
        intents=discord.Intents.none(), allowed_mentions=discord.AllowedMentions.none()
    ).run(os.environ["DISCORD_BOT_TOKEN"])
