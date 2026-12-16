"""Optional scaled labels for Foot. ANSI remains the base layer and fallback."""

import os
import re
import struct
from functools import lru_cache
from math import tau

try:
    import cairo
except ImportError:
    cairo = None


def terminal_size(fd):
    import fcntl
    import termios

    rows, cols, width, height = struct.unpack(
        "HHHH", fcntl.ioctl(fd, termios.TIOCGWINSZ, bytes(8))
    )
    if (
        cairo
        and os.getenv("TERM", "").startswith("foot")
        and not os.getenv("TMUX")
        and cols
        and rows
        and width % cols == 0
        and height % rows == 0
        and 4 <= width // cols <= 48
        and 8 <= height // rows <= 96
    ):
        return cols, rows, (width // cols, height // rows)
    return cols, rows, None


def draw_text(ctx, label, x, y, size, max_width, bold=True):
    # Scale the actual ink bounds. Font advances include asymmetric side bearings.
    ctx.save()
    ctx.select_font_face(
        "DejaVu Sans",
        cairo.FONT_SLANT_NORMAL,
        cairo.FONT_WEIGHT_BOLD if bold else cairo.FONT_WEIGHT_NORMAL,
    )
    ctx.set_font_size(100)
    bx, by, w, h, *_ = ctx.text_extents(label)
    if w and h:
        scale = min(size / h, max_width / w)
        ctx.translate(x, y)
        ctx.scale(scale, scale)
        ctx.move_to(-bx - w / 2, -by - h / 2)
        ctx.text_path(label)
        ctx.fill()
    ctx.restore()


def draw_label(ctx, label, w, h):
    x, y = w / 2, h / 2
    side = min(w, h)
    if w < h and len(label) == 1 and label.isalpha():
        draw_text(ctx, label, x, y, h * 0.59, w * 0.95)
        return
    if not label.strip():
        return
    if label in ("link-eq", "link-diff"):
        ctx.set_line_width(max(2, side * 0.105))
        if label == "link-eq":
            for offset in (-0.14, 0.14):
                ctx.move_to(x - side * 0.32, y + side * offset)
                ctx.line_to(x + side * 0.32, y + side * offset)
        else:
            for sign in (-1, 1):
                ctx.move_to(x - side * 0.245, y - sign * side * 0.245)
                ctx.line_to(x + side * 0.245, y + sign * side * 0.245)
        ctx.stroke()
    elif label == "·":
        ctx.arc(x, y, side * 0.026, 0, tau)
        ctx.fill()
    elif label[-1] in "▭▯□" and len(label) > 1:
        # Show the requested aspect ratio directly around the area.
        a, b = {"▭": (0.76, 0.46), "▯": (0.46, 0.76), "□": (0.56, 0.56)}[label[-1]]
        ctx.set_line_width(max(1.6, side * 0.022))
        ctx.rectangle(x - side * a / 2, y - side * b / 2, side * a, side * b)
        ctx.stroke()
        draw_text(ctx, label[:-1], x, y, side * 0.25, side * 0.35)
    elif label == "☾":
        ctx.arc(x, y, side * 0.245, 0, tau)
        ctx.fill()
        ctx.set_operator(cairo.OPERATOR_CLEAR)
        ctx.arc(x + side * 0.11, y - side * 0.07, side * 0.208, 0, tau)
        ctx.fill()
        ctx.set_operator(cairo.OPERATOR_OVER)
    else:
        size = 0.41
        if label in ("♛", "◆", "★", "☀", "☾", "■", "□", "●", "○"):
            size = 0.55 if label in ("☀", "♛") else 0.46
        elif label == "×":
            size = 0.34
        draw_text(ctx, label, x, y, side * size, w * 0.8, bold=label not in ("☀", "♛"))


def encode(mask, width, height, stride, fg, bg, frame):
    # Sixel defines colours as percentages. Use sixteen antialiasing levels
    # and leave the transparent background to the ordinary text cells.
    first, last = bytes.fromhex(bg), bytes.fromhex(fg)
    out = [f'\033P0;1;0q"1;1;{width};{height}']
    for k in range(1, 16):
        components = [
            round((a * (15 - k) + b * k) * 100 / (15 * 255))
            for a, b in zip(first, last)
        ]
        out.append(f"#{k};2;" + ";".join(map(str, components)))
    if frame:
        out.append(
            "#16;2;" + ";".join(str(round(c * 100 / 255)) for c in bytes.fromhex(frame))
        )
    border = max(2, min(width, height) // 40) if frame else 0
    for top in range(0, height, 6):
        planes = {}
        for y in range(top, min(height, top + 6)):
            bit = 1 << (y - top)
            for x in range(width):
                k = (mask[y * stride + x] + 8) // 17
                if (
                    border
                    and border <= min(x, y, width - 1 - x, height - 1 - y) < 2 * border
                ):
                    k = 16
                if not k:
                    continue
                if k not in planes:
                    planes[k] = bytearray(b"?" * width)
                planes[k][x] += bit
        if top:
            out.append("-")
        for k, line in planes.items():
            data = line.rstrip(b"?").decode("ascii")
            data = re.sub(r"(.)\1{3,}", lambda m: f"!{len(m[0])}{m[1]}", data)
            out.append(f"$#{k}{data}")
    out.append("\033\\")
    return "".join(out)


# Outlines become illegible when sampled at five pixels across. For word
# tiles use explicit five-bit rows, keeping the 5 by 7 alphabet unambiguous.
LETTERS = {
    "A": (14, 17, 17, 31, 17, 17, 17),
    "B": (30, 17, 17, 30, 17, 17, 30),
    "C": (15, 16, 16, 16, 16, 16, 15),
    "D": (30, 17, 17, 17, 17, 17, 30),
    "E": (31, 16, 16, 30, 16, 16, 31),
    "F": (31, 16, 16, 30, 16, 16, 16),
    "G": (15, 16, 16, 23, 17, 17, 15),
    "H": (17, 17, 17, 31, 17, 17, 17),
    "I": (14, 4, 4, 4, 4, 4, 14),
    "J": (7, 2, 2, 2, 2, 18, 12),
    "K": (17, 18, 20, 24, 20, 18, 17),
    "L": (16, 16, 16, 16, 16, 16, 31),
    "M": (17, 27, 21, 21, 17, 17, 17),
    "N": (17, 17, 25, 21, 19, 17, 17),
    "O": (14, 17, 17, 17, 17, 17, 14),
    "P": (30, 17, 17, 30, 16, 16, 16),
    "Q": (14, 17, 17, 17, 21, 18, 13),
    "R": (30, 17, 17, 30, 20, 18, 17),
    "S": (15, 16, 16, 14, 1, 1, 30),
    "T": (31, 4, 4, 4, 4, 4, 4),
    "U": (17, 17, 17, 17, 17, 17, 14),
    "V": (17, 17, 17, 17, 17, 10, 4),
    "W": (17, 17, 17, 21, 21, 21, 10),
    "X": (17, 17, 10, 4, 10, 17, 17),
    "Y": (17, 17, 10, 4, 4, 4, 4),
    "Z": (31, 1, 2, 4, 8, 16, 31),
}


def pixel_letter(ctx, label, width, height):
    step = max(
        1, min(width // 5, round(height * (0.65 if width < height else 0.46) / 7))
    )
    x0 = (width - 5 * step) // 2
    y0 = (height - 7 * step) // 2
    for j, row in enumerate(LETTERS[label]):
        for i in range(5):
            if row & (16 >> i):
                ctx.rectangle(x0 + i * step, y0 + j * step, step, step)
    ctx.fill()


@lru_cache(maxsize=256)
def tile(width, height, label, fg, bg, frame=None, fixed=False, pixel=False):
    mask = cairo.ImageSurface(cairo.FORMAT_A8, width, height)
    ctx = cairo.Context(mask)
    ctx.set_source_rgba(1, 1, 1, 1)
    if pixel and label in LETTERS and width >= 5:
        pixel_letter(ctx, label, width, height)
    elif pixel and label.strip() and label != "·":
        # Rasterize at a small integer resolution, then enlarge without filtering.
        step = max(2, round(min(width, height) / 24))
        w, h = max(1, round(width / step)), max(1, round(height / step))
        reduced = cairo.ImageSurface(cairo.FORMAT_A8, w, h)
        small = cairo.Context(reduced)
        small.set_antialias(cairo.ANTIALIAS_NONE)
        draw_label(small, label, w, h)
        ctx.save()
        ctx.scale(width / w, height / h)
        ctx.set_source_surface(reduced)
        ctx.get_source().set_filter(cairo.FILTER_NEAREST)
        ctx.paint()
        ctx.restore()
    else:
        draw_label(ctx, label, width, height)
    if fixed:
        inset = min(width, height) * 0.11
        ctx.arc(inset, inset, max(2, inset * 0.27), 0, tau)
        ctx.fill()
    mask.flush()
    return encode(mask.get_data(), width, height, mask.get_stride(), fg, bg, frame)
