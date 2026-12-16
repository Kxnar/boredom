"""Render the server's completed games as a single Discord attachment."""

from functools import lru_cache
from io import BytesIO
from math import cos, pi, sin
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from .boards import DISPLAY as TITLES

INK = "#121418"
CARD = "#1d2026"
WHITE = "#f5f6f9"
FAINT = "#afb6c2"
GOLD = "#ffc45c"
MINT = "#90dfae"
BLUE = "#98bafe"
ORANGE = "#ffa28b"
PURPLE = "#c5acff"


@lru_cache
def font(size, bold=False):
    for family in ("DejaVuSans", "NotoSans"):
        file = (
            family
            + ("-Bold" if bold else "-Regular" if family == "NotoSans" else "")
            + ".ttf"
        )
        for base in (
            "/usr/share/fonts/truetype/dejavu",
            "/usr/share/fonts/TTF",
            "/usr/share/fonts/noto",
        ):
            path = Path(base) / file
            if path.exists():
                return ImageFont.truetype(str(path), size)
    return ImageFont.load_default(size=size)


def logo(draw, game, x, y, background=CARD, scale=1):
    def point(i, j):
        return x + i * scale, y + j * scale

    def circle(cx, cy, r, colour):
        draw.ellipse((point(cx - r, cy - r), point(cx + r, cy + r)), colour)

    if game == "binary":
        circle(-21, -10, 15, GOLD)
        for j in range(8):
            a = j * pi / 4
            draw.line(
                [point(-21 + r * cos(a), -10 + r * sin(a)) for r in (21, 27)],
                GOLD,
                4 * scale,
            )
        circle(20, 10, 24, BLUE)
        circle(30, 0, 21, background)
    elif game == "crowns":
        draw.polygon(
            [
                point(i, j)
                for i, j in (
                    (-40, -20),
                    (-19, -6),
                    (0, -34),
                    (19, -6),
                    (40, -20),
                    (32, 16),
                    (-32, 16),
                )
            ],
            PURPLE,
        )
        draw.rounded_rectangle((point(-30, 22), point(30, 28)), 2 * scale, PURPLE)
    elif game == "circuit":
        path = [
            point(i, j)
            for i, j in ((-34, 25), (-34, -25), (0, -25), (0, 25), (34, 25), (34, -25))
        ]
        draw.line(path, MINT, 8 * scale, joint="curve")
        circle(-34, 25, 10, MINT)
        circle(34, -25, 10, MINT)
    elif game == "trails":
        draw.line(
            [
                point(a, b)
                for a, b in [(-34, -25), (-17, 25), (0, -8), (17, 25), (34, -25)]
            ],
            "#65d0d2",
            10 * scale,
            joint="curve",
        )
    elif game == "ladder":
        for offset in (-22, 22):
            draw.line((point(offset, -34), point(offset, 34)), "#ff97b2", 9 * scale)
        for offset in (-23, 0, 23):
            draw.line((point(-22, offset), point(22, offset)), "#ff97b2", 8 * scale)
    elif game == "link":
        for size, colour in ((35, GOLD), (28, background), (16, GOLD), (9, background)):
            circle(0, 0, size, colour)
    elif game == "patches":
        for left, t, r, b, c in [
            (-36, -36, 3, 3, ORANGE),
            (8, -36, 36, 36, GOLD),
            (-36, 8, 3, 36, "#ec8eaa"),
        ]:
            draw.rounded_rectangle((point(left, t), point(r, b)), 4 * scale, c)
    else:
        count = 2 if game == "fusion" else 3
        step = 78 // count
        for i in range(count**2):
            left = -39 + i % count * step
            top = -39 + i // count * step
            label = ""
            if game == "fusion":
                colour = (MINT, GOLD, ORANGE, "#404654")[i]
                label = "248 "[i]
            elif game == "five":
                colour = ("#444c59", GOLD, MINT)[int("010112220"[i])]
            else:
                label = "16  2  35"[i]
                colour = BLUE if label.strip() else "#414b61"
            draw.rounded_rectangle(
                (point(left, top), point(left + step - 4, top + step - 4)),
                3 * scale,
                colour,
            )
            draw.text(
                point(left + step // 2 - 2, top + step // 2 - 3),
                label,
                INK,
                font((20 if count == 2 else 15) * scale, True),
                anchor="mm",
            )


def score(row):
    if row["game"] == "five":
        return f"{row['guesses']}/6"
    minutes, ms = divmod(row["elapsed_ms"], 60000)
    return f"{minutes:02}:{ms // 1000:02}.{ms % 1000:03}"


def render(day, wins, photos):
    panels = [(game, [w for w in wins if w["game"] == game][:10]) for game in TITLES]
    panels = [(game, rows) for game, rows in panels if rows]
    cols = 2 if len(panels) == 4 else min(3, len(panels))
    width, gap = 448, 16
    blocks = [panels[i : i + cols] for i in range(0, len(panels), cols)]
    heights = [176 + max(len(rows) for _, rows in block) * 54 for block in blocks]
    image = Image.new(
        "RGB", (cols * (width + gap) + gap, 68 + sum(heights) + gap * len(blocks)), INK
    )
    draw = ImageDraw.Draw(image)
    draw.text((22, 30), "BOREDOM", GOLD, font(21, True), anchor="lm")
    draw.text((image.width - 22, 30), day + "  PT", FAINT, font(19), anchor="rm")
    mask = Image.new("L", (38, 38))
    ImageDraw.Draw(mask).ellipse((0, 0, 37, 37), 255)
    y = 60
    for block, height in zip(blocks, heights):
        for j, (game, rows) in enumerate(block):
            x = gap + j * (width + gap) + (cols - len(block)) * (width + gap) // 2
            draw.rounded_rectangle(
                (x, y, x + width, y + height), 22, CARD, "#343942", 2
            )
            draw.text(
                (x + width // 2, y + 32),
                TITLES[game],
                WHITE,
                font(27, True),
                anchor="mm",
            )
            logo(draw, game, x + width // 2, y + 102)
            draw.line((x + 18, y + 155, x + width - 18, y + 155), "#353a43", 2)
            for k, row in enumerate(rows):
                cy = y + 189 + 54 * k
                colour = GOLD if row["rank"] == 1 else FAINT
                draw.text(
                    (x + 29, cy), str(row["rank"]), colour, font(19, True), anchor="mm"
                )
                photo = photos.get(row["player_id"])
                name = row["username"]
                if photo:
                    with Image.open(BytesIO(photo)) as avatar:
                        image.paste(
                            avatar.convert("RGB").resize(
                                (38, 38), Image.Resampling.LANCZOS
                            ),
                            (x + 51, cy - 19),
                            mask,
                        )
                else:
                    draw.ellipse((x + 51, cy - 19, x + 89, cy + 19), "#414959")
                    draw.text(
                        (x + 70, cy),
                        name[0].upper(),
                        WHITE,
                        font(19, True),
                        anchor="mm",
                    )
                face = font(20, True)
                label = name
                while len(label) > 1 and draw.textlength(label, font=face) > 191:
                    label = label[:-2] + "…"
                draw.text((x + 101, cy), label, WHITE, face, anchor="lm")
                draw.text(
                    (x + width - 20, cy),
                    score(row),
                    colour,
                    font(20, True),
                    anchor="rm",
                )
        y += height + gap
    stream = BytesIO()
    image.save(stream, format="PNG")
    stream.seek(0)
    return stream


@lru_cache
def display_font(size):
    try:
        face = ImageFont.truetype("Rubik%5Bwght%5D.ttf", size)
        face.set_variation_by_axes([700])
        return face
    except (OSError, ValueError):
        return font(size, True)


@lru_cache
def result_background(game):
    # Supersample the frame and game mark once per game.
    image = Image.new("RGB", (2048, 1120), "#141414")
    draw = ImageDraw.Draw(image)
    panel = "#1b1b1c"
    draw.rounded_rectangle((352, 376, 1695, 1039), 72, panel, "#373739", 4)
    draw.line((1024, 540, 1024, 876), "#39393b", 4)
    logo(draw, game, 1360, 640, panel, scale=4)
    draw.text((1360, 906), TITLES[game], WHITE, display_font(80), anchor="mm")
    return image.resize((1024, 560), Image.Resampling.LANCZOS)


def paste_disc(image, source, x):
    mask = Image.new("L", (464, 464))
    ImageDraw.Draw(mask).ellipse((0, 0, 463, 463), 255)
    image.paste(
        source.resize((232, 232), Image.Resampling.LANCZOS),
        (x - 116, 238),
        mask.resize((232, 232), Image.Resampling.LANCZOS),
    )


def result_card(name, game, elapsed, won, photo):
    """Only the heading and portrait vary between players of the same game."""
    image = result_background(game).copy()
    draw = ImageDraw.Draw(image)
    result = score({"game": game, "elapsed_ms": elapsed}) if won else "Out of guesses"
    draw.text(
        (512, 95),
        result,
        "#8ff5b7" if won else GOLD,
        display_font(104 if won else 70),
        anchor="mm",
    )
    if photo:
        try:
            with Image.open(BytesIO(photo)) as avatar:
                paste_disc(image, avatar.convert("RGB"), 344)
        except (ValueError, OSError):
            photo = None
    if not photo:
        draw.ellipse((228, 238, 459, 469), "#30323e")
        draw.text((344, 354), name[0].upper(), WHITE, display_font(94), anchor="mm")
    stream = BytesIO()
    image.save(stream, format="PNG")
    stream.seek(0)
    return stream
