"""Cell-based truecolour terminal display. The same drawing calls register mouse targets."""

from functools import lru_cache
from math import isqrt

from .puzzles import OPERATIONS, merge_result, feedback, neighbors, patch_label, rectangle, sudoku_peers

PALETTES = {
    # canvas, tile, key, muted, bright, accent, success, error, focus, dim
    "Midnight": "0c0e0c 1a1e26 222832 a4b0c1 f8fbff ffc45c 83d691 ff827a 394350 788494",
    "Caelus": "101010 202020 2c2724 c8bcb5 fff4eb ff884d b2da91 ff7575 513c30 988880",
    "Glacier": "0f1420 1c2538 263249 a2bad9 f0f5ff 7bcfff acedbf ff849a 364f70 778fb1",
    "Plum": "18131e 2a2136 372a45 bfb1d0 fff4ff f7add6 a4dfca ff927e 553966 9a81ab",
    "Daylight": "faf7ef e8e4d9 dddbd1 4b5162 1b2430 ffbd43 78ce91 b32c41 d2ccbb 6b7080",
}
PALETTE_COLORS = {
    name: {
        **dict(zip("btkmfagrsd", spec.split())),
        "ink": "101318",
        "white": "ffffff",
    }
    for name, spec in PALETTES.items()
}


@lru_cache(maxsize=256)
def _rgb(h):
    return f"{int(h[0:2], 16)};{int(h[2:4], 16)};{int(h[4:6], 16)}"
STYLES = ("Text", "Pixel art")
SYMBOLS = {
    "Sky": ("☀", "☾", "♛"),
    "Tiles": ("■", "□", "◆"),
    "Digits": ("0", "1", "Q"),
    "Ink": ("●", "○", "★"),
    "X / O": ("X", "O", "♕"),
}
REGIONS = [
    "f9a08b",
    "82cfb4",
    "9bb3ff",
    "f8d076",
    "bf9cea",
    "89d2ec",
    "e794b9",
    "9db977",
    "c5c4bb",
    "c88767",
]
# Alternate light and dark regions where they touch. The outline of each
# territory remains visible even when two hues look similar.
VIVID = ("ffcf36", "5242aa", "22dcc1", "ac284d", "9deb4b", "1a6097", "ff8245", "f1abef")


@lru_cache
def region_palette(regions, n):
    adj = [set() for _ in range(n)]
    for i, a in enumerate(regions):
        adj[a].update(regions[j] for j in neighbors(i, n) if regions[j] != a)
    order = sorted(range(n), key=lambda a: -len(adj[a]))
    colors = {}
    available = list(VIVID)
    if n > len(available):
        available += REGIONS[: n - len(available)]

    def distance(a, b):
        def rgb(c):
            return bytes.fromhex(c)

        r, g, b = [x - y for x, y in zip(rgb(a), rgb(b))]
        return r * r + g * g + b * b + 3 * (0.25 * r + 0.65 * g + 0.1 * b) ** 2

    for a in order:
        adjacent = [colors[j] for j in sorted(adj[a]) if j in colors]
        color = max(
            available, key=lambda c: min((distance(c, d) for d in adjacent), default=0)
        )
        colors[a] = color
        available.remove(color)
    return tuple(colors[i] for i in range(n))


LOGO = [
    "▄▄▄   ▄▄▄  ▄▄▄  ▄▄▄▄ ▄▄▄   ▄▄▄  ▄   ▄",
    "█▄▄▀ █   █ █▄▄▀ █▄▄  █  █ █   █ █▀▄▀█",
    "█▄▄▀  ▀▄▄▀ █  █ █▄▄▄ █▄▄▀  ▀▄▄▀ █   █",
]


# The terminal's regular symbols stay small when the board grows. Use blocks
# for an optically centred silhouette without changing the user's font.
PIECES = {
    "Tiles": (("▄▄▄▄▄", "█████", "▀▀▀▀▀"), ("▄▄▄▄▄", "█   █", "▀▀▀▀▀")),
    "Digits": (("█▀█", "█ █", "█▄█"), ("▄█ ", " █ ", "▄█▄")),
    "X / O": (("▀▄ ▄▀", "  █  ", "▄▀ ▀▄"), (" ▄▄▄ ", "█   █", " ▀▀▀ ")),
    "Ink": ((" ▄█▄ ", "█████", " ▀█▀ "), (" ▄█▄ ", "█   █", " ▀█▀ ")),
}
# Each pair of scanlines becomes one row of two-colour half blocks.
# The digits encode coverage, so the silhouettes work against every theme.
SKY = (
    ("0003000", "0608060", "-09990-", "-09990-", "0608060", "0003000"),
    ("0000000", "0069800", "0794000", "0797100", "0069980", "0000000"),
)
LARGE_SKY = (
    (
        "000000000",
        "000060000",
        "060000060",
        "000797000",
        "609999906",
        "609999906",
        "000797000",
        "060000060",
        "000060000",
        "000000000",
    ),
    (
        "000000000",
        "000356000",
        "002996000",
        "009980000",
        "039990000",
        "039996000",
        "009999830",
        "002999950",
        "000356100",
        "000000000",
    ),
)


# Each character used for layout takes one terminal cell.
class Canvas:
    def __init__(self, w, h, theme, symbol, style="Pixel art", cell=None):
        self.cell = cell
        self.graphics = {}
        self.w, self.h = w, h
        self.cx = w // 2
        self.cy = (h - 3) // 2
        self.theme = theme
        self.symbol = symbol
        self.style = style
        self.glyphs = SYMBOLS[symbol]
        self.colors = PALETTE_COLORS[theme]
        self.rows = [[(" ", "m", "b", False)] * w for _ in range(h)]
        self.hits = {}

    def put(self, x, y, text, fg="m", bg="b", bold=False, action=None):
        if self.theme == "Daylight" and bg in ("b", "t", "k", "s"):
            fg = {"a": "8a5000", "g": "19643e", "9fb7fe": "325aa2"}.get(fg, fg)
        if 0 <= y < self.h:
            for j, ch in enumerate(text, x):
                if 0 <= j < self.w:
                    self.rows[y][j] = (ch, fg, bg, bold)
                    if action is not None:
                        self.hits[j, y] = action

    def center(self, y, text, *args, **kwargs):
        self.put(self.cx - len(text) // 2, y, text, *args, **kwargs)

    def bar(self, y, items):
        # Keep the keys clickable, including their labels.
        width = sum(len(k) + len(label) + bool(label) for k, label, _ in items) + 3 * (
            len(items) - 1
        )
        if width > self.w:
            items = [(k, "", a) for k, l, a in items]
            width = sum(len(k) for k, _, _ in items) + 3 * (len(items) - 1)
        x = self.cx - width // 2
        for i, (k, label, action) in enumerate(items):
            if i:
                self.put(x - 3, y, " · ", "a")
            self.put(x, y, k, "a", action=action)
            x += len(k)
            if label:
                self.put(x, y, " " + label, action=action)
                x += len(label) + 1
            x += 3

    def ansi(self, last=None):
        same = last and (self.w, self.h, self.theme, self.cell) == (
            last.w,
            last.h,
            last.theme,
            last.cell,
        )
        dirty = {
            y for y, row in enumerate(self.rows) if not same or last.rows[y] != row
        }
        if same:
            for key in self.graphics.keys() | last.graphics.keys():
                if self.graphics.get(key) != last.graphics.get(key):
                    _, y, h = key
                    dirty.update(range(y, y + h))

        colors = self.colors
        sgr = {}
        out = []
        style = None
        for y, row in enumerate(self.rows):
            if y not in dirty:
                continue
            out.append(f"\033[{y + 1};1H")
            for char, fg, bg, bold in row:
                cur = (fg, bg, bold)
                if style != cur:
                    style = cur
                    seq = sgr.get(cur)
                    if seq is None:
                        seq = (
                            f"\033[0;{1 if bold else 22};"
                            f"38;2;{_rgb(colors.get(fg, fg))};"
                            f"48;2;{_rgb(colors.get(bg, bg))}m"
                        )
                        sgr[cur] = seq
                    out.append(seq)
                out.append(char)
        for (x, y, h), graphic in self.graphics.items():
            if any(row in dirty for row in range(y, y + h)):
                out.append(f"\033[{y + 1};{x + 1}H" + graphic)
        frame = "".join(out) + "\033[0m"
        return "\033[?2026h" + frame + "\033[?2026l" if self.cell else frame

    def keyboard(self, y, marks=None, extra=False, step=2, brackets=True):
        marks = marks or {}
        for r, letters in enumerate(("QWERTYUIOP", "ASDFGHJKL", "ZXCVBNM")):
            x = self.cx - (len(letters) * 4 - 1) // 2
            for j, ch in enumerate(letters):
                self.tile(
                    x + j * 4,
                    y + r * step,
                    ch,
                    marks.get(ch, -1),
                    "k",
                    ch.lower(),
                    brackets,
                )
        self.put(self.cx - 19, y + step * 2, "ENTER", "f", "k", True, "enter")
        self.put(self.cx + 15, y + step * 2, "BKSP ", "f", "k", True, "backspace")
        if extra:
            self.center(y + step * 2 + 1, "  space  ", "m", "t", action=" ")

    def tile(self, x, y, ch, mark=-1, bg="t", action=None, brackets=True):
        fg, bg = [("m", "b"), ("ink", "a"), ("ink", "g"), ("f", bg)][mark]
        label = f"[{ch}]" if mark == 1 and brackets else f" {ch} "
        self.put(x, y, label, fg, bg, True, action)
        if action is None and ch.strip() and self.cell and self.style == "Pixel art":
            self.put(x + 1, y, " ", fg, bg)
            self.label_image(x + 1, y, 0, 0, ch, fg, bg, pixel=True)

    def five(self, g):
        keys = g.options["keyboard"]
        step = 2 if self.h >= 2 * g.attempts + 11 or not keys else 1
        gap = min(5, max(2, self.h - 2 * g.attempts - 9))
        span = (g.attempts - 1) * step + (gap + step * 2 if keys else 0)
        y = max(0, self.cy - (span + 1) // 2 - (1 if self.h >= 30 else 0))
        marks = {}
        for i in range(g.attempts):
            word = (
                g.guesses[i]
                if i < len(g.guesses)
                else g.entry
                if i == len(g.guesses)
                else ""
            )
            result = feedback(g.answer, word) if i < len(g.guesses) else [-1] * g.n
            for j, ch in enumerate(word.ljust(g.n)):
                mark = result[j]
                self.tile(
                    self.cx - 2 * g.n + 1 + j * 4,
                    y + step * i,
                    ch,
                    mark,
                    "k" if ch != " " else "t",
                    brackets=g.options["brackets"],
                )
                if mark >= 0:
                    marks[ch] = max(marks.get(ch, -1), mark)
        if keys:
            self.keyboard(
                y + (g.attempts - 1) * step + gap,
                marks if g.options["keymarks"] else {},
                step=step,
                brackets=g.options["brackets"],
            )

    def sky_piece(self, x, y, pixels, fg, bg, action):
        def rgb(key):
            return bytes.fromhex(self.colors.get(key, key))

        if self.theme == "Daylight" and bg in ("s", "t"):
            fg = "8a5000" if fg == "a" else "325aa2"
        first, last = rgb(bg), rgb(fg)
        shades = [
            bytes((a * (9 - k) + b * k + 4) // 9 for a, b in zip(first, last)).hex()
            for k in range(10)
        ]
        for j in range(0, len(pixels), 2):
            for i, (upper, lower) in enumerate(zip(pixels[j], pixels[j + 1])):
                tx, ty = x - len(pixels[j]) // 2 + i, y - len(pixels) // 4 + j // 2
                if upper == lower == "-":
                    self.put(tx, ty, "╶" if tx < x else "╴", fg, bg, True, action)
                else:
                    self.put(
                        tx,
                        ty,
                        "▀",
                        shades[int(upper)],
                        shades[int(lower)],
                        action=action,
                    )

    def binary_piece(self, x, y, v, fg, bg, action, style, large=False):
        if style == "Text":
            self.put(x, y, self.glyphs[v - 1], fg, bg, True, action)
        elif self.symbol == "Sky":
            self.sky_piece(x, y, (LARGE_SKY if large else SKY)[v - 1], fg, bg, action)
        else:
            art = PIECES[self.symbol][v - 1]
            for j, part in enumerate(art):
                self.put(
                    x - len(part) // 2,
                    y - len(art) // 2 + j,
                    part,
                    fg,
                    bg,
                    True,
                    action,
                )

    def label_image(
        self,
        x,
        y,
        half_w,
        half_h,
        label,
        fg,
        bg,
        focused=False,
        fixed=False,
        pixel=False,
    ):
        from . import foot

        width, height = self.cell
        accent = self.colors[
            "white"
            if bg in ("5242aa", "ac284d", "1a6097")
            else "a"
            if bg in ("t", "k", "s", "ink", "000000")
            else "ink"
        ]
        if self.theme == "Daylight" and bg in ("b", "k", "s", "t"):
            fg = {"a": "8a5000", "g": "19643e", "9fb7fe": "325aa2"}.get(fg, fg)
        self.graphics[x - half_w, y - half_h, 2 * half_h + 1] = foot.tile(
            width * (2 * half_w + 1),
            height * (2 * half_h + 1),
            label,
            self.colors.get(fg, fg),
            self.colors.get(bg, bg),
            accent if focused else None,
            fixed,
            pixel,
        )

    def grid(self, g):
        n = g.n
        kind = g.kind
        # Odd cell dimensions and odd gaps leave an exact centre for both
        # symbols and edge clues. Reserve the last rows for actions/status.
        opts = g.options
        small = opts["scale"] == "Compact"
        extra = 6 if opts["coords"] or opts.get("counts") else 0
        wide = not small and self.w >= 10 * n - 1 + extra and self.h >= 4 * n + 6
        huge = (
            opts["scale"] in ("Auto", "Large")
            and self.w >= 14 * n - 1 + extra
            and self.h >= 6 * n + 7
        )
        half_w, half_h = (
            (5, 2)
            if huge
            else (3, 1)
            if wide
            else (2, 0)
            if self.w >= 8 * n - 1 + extra
            else (1, 0)
        )
        dx, dy = 2 * half_w + 4, 2 * half_h + 2
        # Large archive crown boards have no edge clues, so the row
        # gutters can collapse on a standard 80 × 24 terminal.
        if kind == "crowns" and self.h < n * 2 + 3:
            dy = 1
        if dx * n + extra > self.w + 1:
            dx = 4
        x0 = self.cx - (n - 1) * dx // 2
        y0 = max(half_h, (self.h - 6 - (n - 1) * dy) // 2)
        left = x0 - half_w
        right = x0 + dx * (n - 1) + half_w
        top = y0 - half_h
        bottom = y0 + dy * (n - 1) + half_h
        if kind == "sudoku":
            h = isqrt(n)
            w = n // h
            mids = [x0 + j * dx - dx // 2 for j in range(w, n, w)]
            for mid in mids:
                for row in range(top, bottom + 1):
                    self.put(mid, row, "│", "d")
            for j in range(h, n, h):
                row = y0 + dy * j - dy // 2
                self.put(left, row, "─" * (right - left + 1), "d")
                for mid in mids:
                    self.put(mid, row, "┼", "d")
        if opts["coords"] or ("\n" in g.note and left >= 4 and top >= 1):
            for j in range(n):
                self.put(left - 4, y0 + j * dy, str(j + 1).rjust(2), "m")
                self.put(x0 + j * dx, top - 1, chr(65 + j), "m")
        if kind == "binary" and opts["counts"]:
            def remaining(line):
                quota = n // 2
                return f"{max(0, quota - line.count(1))}/{max(0, quota - line.count(2))}"

            for j in range(n):
                row = g.board[j * n : (j + 1) * n]
                col = g.board[j::n]
                self.put(right + 2, y0 + j * dy, remaining(row), "m")
                self.put(
                    x0 + j * dx - 1, bottom + 1, remaining(col), "m"
                )
        if kind == "crowns":
            palette = (
                region_palette(tuple(g.regions), n)
                if opts["contrast"] == "Vivid"
                else REGIONS
            )
            attacked = g.attacked() if opts["exclude"] else set()
        scaled = (
            self.cell
            and half_h
            and not (kind == "binary" and self.style == "Pixel art")
        )
        bad = g.errors(visible=True)
        chosen = set()
        if kind == "patches" and g.pick is not None:
            chosen = rectangle(g.pick, g.pos, n)
        for i, v in enumerate(g.board):
            r, c = divmod(i, n)
            x, y = x0 + dx * c, y0 + dy * r
            bg, fg = "t", "f"
            label = " "
            fixed = False
            if kind == "sudoku":
                if opts["peers"] and i in sudoku_peers(n)[g.pos]:
                    bg = "k"
                if opts["matches"] and v and v == g.board[g.pos]:
                    bg = "s"
            if kind in ("sudoku", "binary"):
                fixed = i in g.fixed
                if v:
                    label = str(v)
                    fg = (
                        ("a" if v == 1 else "9fb7fe")
                        if kind == "binary"
                        else ("f" if fixed else "g")
                    )
                    if kind == "binary" and self.symbol == "Tiles":
                        bg, fg = ("white", "ink") if v == 1 else ("000000", "white")
            elif kind == "crowns":
                bg = palette[g.regions[i]]
                fg = "white" if bg in ("5242aa", "ac284d", "1a6097") else "ink"
                label = ("·" if i in attacked else " ", "×", self.glyphs[2])[v]
                if opts["contrast"] == "Vivid" and half_h:
                    # Darker seams connect cells within a region. Keep the
                    # full canvas gap between two different regions.
                    seam = bytes(int(v * 0.58) for v in bytes.fromhex(bg)).hex()
                    east = c < n - 1 and g.regions[i + 1] == g.regions[i]
                    south = r < n - 1 and g.regions[i + n] == g.regions[i]
                    if east:
                        self.bridge(x, y, True, dx, dy, seam, True)
                    if south:
                        self.bridge(x, y, False, dx, dy, seam, True)
                    if east and south and g.regions[i + n + 1] == g.regions[i]:
                        self.put(x + half_w + 1, y + half_h + 1, "   ", seam, seam)
            elif kind == "fusion":
                if v:
                    bg = (
                        "a" if v < 0 else REGIONS[(v.bit_length() - 1) % len(REGIONS)]
                    )
                    label = OPERATIONS.get(v, str(v))
                    fg = "ink"
                    if not opts["colours"]:
                        bg, fg = "k", "f"
                    if (
                        opts["targets"]
                        and g.pick is not None
                        and i in neighbors(g.pick, n)
                        and merge_result(g.board[g.pick], v) is not None
                    ):
                        bg, fg = "a", "ink"
            elif kind == "patches":
                label = patch_label(g.labels[i]) if i in g.labels else " "
                for j, box in enumerate(g.pieces):
                    if i in box:
                        bg, fg = (
                            (REGIONS[j % len(REGIONS)], "ink")
                            if opts["fill"]
                            else ("s", "f")
                        )
                        for d in (1, n):
                            if i + d in box and (d == n or c < n - 1):
                                self.bridge(x, y, d == 1, dx, dy, bg, box=True)
                if i in chosen and opts["preview"]:
                    bg, fg = "s", "f"
            elif kind in ("circuit", "trails"):
                label = (
                    str(g.labels.get(i, "·" if opts["dots"] else " "))
                    if kind == "circuit"
                    else v
                )
                if (
                    kind == "circuit"
                    and opts["next"]
                    and g.labels.get(i) == 1 + sum(j in g.labels for j in g.path)
                ):
                    bg = "s"
                if kind == "trails" and v == "·":
                    label, bg = " ", "d"
                paths = [g.path] if kind == "circuit" else [g.path] + g.found
                for j, path in enumerate(paths):
                    if i in path:
                        bg = "a" if not j else REGIONS[j]
                        fg = "ink"
                        if label == "·":
                            label = " "
                        for d in (1, n):
                            if (
                                i + d in path
                                and abs(path.index(i) - path.index(i + d)) == 1
                            ):
                                self.bridge(x, y, d == 1, dx, dy, bg, box=False)
                if kind == "circuit":
                    if (i, i + 1) in g.walls:
                        for ty in range(y - half_h, y + half_h + 1):
                            self.put(x + dx // 2, ty, "┃", "r")
                    if (i, i + n) in g.walls:
                        self.put(x - half_w, y + dy // 2, "━" * (2 * half_w + 1), "r")
            if i in bad:
                bg, fg = "r", "ink" if self.theme != "Daylight" else "white"
            if g.pick == i:
                bg, fg = "g", "ink"
            focused = g.pos == i and not g.done
            if focused and bg in ("t", "k"):
                bg = "s"
            for ty in range(y - half_h, y + half_h + 1):
                self.put(x - half_w, ty, " " * (2 * half_w + 1), fg, bg, action=i)
            if scaled:
                if kind == "binary" and v:
                    label = self.glyphs[v - 1]
                if label.strip() or focused:
                    self.label_image(
                        x,
                        y,
                        half_w,
                        half_h,
                        label,
                        "d" if label == "·" and kind == "circuit" else fg,
                        bg,
                        focused,
                        fixed,
                        self.style == "Pixel art",
                    )
            elif kind == "binary" and v:
                self.binary_piece(
                    x, y, v, fg, bg, i, self.style if half_h else "Text", huge
                )
            else:
                self.put(x - len(label) // 2, y, label, fg, bg, True, i)
            if kind == "crowns" and opts["regions"] and (half_h or v == 0):
                self.put(
                    x - half_w, y - half_h, chr(65 + g.regions[i]), fg, bg, True, i
                )
            if kind == "sudoku" and g.pencil.get(i):
                marks = sorted(g.pencil[i])
                if half_h:
                    for digit in marks:
                        self.put(
                            x - 2 + 2 * ((digit - 1) % 3),
                            y - 1 + (digit - 1) // 3,
                            str(digit),
                            "m",
                            bg,
                            action=i,
                        )
                else:
                    self.put(
                        x - half_w,
                        y,
                        "".join(map(str, marks))[: 2 * half_w + 1],
                        "m",
                        bg,
                        action=i,
                    )
            if fixed and not scaled:
                mark = fg if self.symbol == "Tiles" or i in bad else "m"
                self.put(x - half_w, y - half_h, "•", mark, bg, True, i)
            if focused and not scaled:
                if self.cell and half_h:
                    self.label_image(x, y, half_w, half_h, " ", fg, bg, focused=True)
                elif dx > 4 or kind == "crowns":
                    self.put(x - half_w - 1, y, "[", "a", action=i)
                    self.put(x + half_w + 1, y, "]", "a", action=i)
            # A drag can cross the gutter without selecting the next tile early.
            for mx in range(x - dx // 2 + 1, x + dx // 2):
                for my in range(y - half_h, y + half_h + 1):
                    self.hits[mx, my] = i
        for (a, b), eq in g.links.items():
            r, c = divmod(a, n)
            x, y = x0 + c * dx, y0 + r * dy
            cx = x + (dx // 2 if b == a + 1 else 0)
            cy = y + (0 if b == a + 1 else dy // 2)
            if self.cell and half_h:
                from . import foot

                self.graphics[cx - 1, cy, 1] = foot.tile(
                    3 * self.cell[0],
                    self.cell[1],
                    "link-eq" if eq else "link-diff",
                    self.colors["f"],
                    self.colors["b"],
                )
            else:
                self.put(cx, cy, "=" if eq else "×", "f", bold=True)
        y = min(bottom + 2, self.h - 5)
        if opts.get("counts") and y <= bottom + 1:
            return
        if y <= bottom:
            return
        if kind == "sudoku":
            self.bar(
                y,
                [(str(i), "", str(i)) for i in range(1, n + 1)]
                + [
                    ("0", "clear", "0"),
                    ("m", "pencil" if not opts["notes"] else "PENCIL ON", "m"),
                ],
            )
            if g.pencil.get(g.pos) and not half_h:
                self.center(
                    y + 1, "notes  " + " ".join(map(str, sorted(g.pencil[g.pos]))), "m"
                )
        elif kind == "binary":
            self.bar(
                y,
                [
                    (
                        "1",
                        "sun" if self.symbol == "Sky" else self.glyphs[0].ljust(3),
                        "1",
                    ),
                    (
                        "2",
                        "moon" if self.symbol == "Sky" else self.glyphs[1].ljust(4),
                        "2",
                    ),
                    ("0", "clear", "0"),
                ],
            )
        elif kind == "crowns":
            self.bar(
                y, [("1", "exclude", "1"), ("2", "crown", "2"), ("0", "clear", "0")]
            )
        elif kind == "trails":
            found = g.found_words()
            hidden = [
                (word[0] if opts["starts"] else "·") + "·" * (len(word) - 1)
                for word in g.words
                if word not in found
            ]
            self.center(y, "  ".join(found + hidden), "g")
            if opts["trace"]:
                self.center(y + 1, " ".join(g.board[i] for i in g.path), "a")
        elif kind == "patches":
            self.center(
                y,
                f"area  {len(chosen)}"
                if chosen and opts["area"]
                else "plain number = area only"
                if g.hard
                else "number = area   ·   match the shape"
                if scaled
                else "▭ wide   ▯ tall   □ square",
                "m",
            )
        elif kind == "fusion":
            self.center(
                y,
                "Pair equal neighbours"
                if g.hard
                else "Pair equal neighbours or use an operator",
                "m",
            )
        else:
            self.center(y, f"{len(g.path)} / {n * n}   ·   end at {len(g.labels)}", "m")

    def bridge(self, x, y, horizontal, dx, dy, bg, box):
        if horizontal:
            radius = dy // 2 - 1 if box else 0
            for ty in range(y - radius, y + radius + 1):
                self.put(x + dx // 2 - 1, ty, "   ", bg, bg)
        else:
            radius = dx // 2 - 2 if box else 0
            self.put(x - radius, y + dy // 2, " " * (2 * radius + 1), bg, bg)

    def words(self, g):
        step = 2 if self.h >= 2 * g.n + 14 else 1
        y = self.cy - (g.n + 3) * step // 2
        if g.kind == "link":
            self.center(
                y - 1,
                f"common link   ·   {len(g.names[0])} letters   ·   {5 - len(g.guesses)} left",
                "a",
            )
            for j in range(5):
                name = g.examples[j] if j <= len(g.guesses) else "·"
                self.center(
                    y + 1 + j * step, name.center(24), "f" if name != "·" else "d", "t"
                )
            self.center(y + 1 + 5 * step, (g.entry + "▏").center(28), "a", "k")
            self.keyboard(y + 3 + 5 * step, extra=True, step=step)
        else:
            self.center(
                y - 1,
                {
                    "solve": "Fill the clues",
                    "sort": "Swap rows to form a chain",
                    "ends": "Solve the end clues",
                }[g.stage],
                "a",
            )
            for i in range(g.n):
                idx = g.row_id(i)
                word, clue = g.rungs[idx]
                if g.hard and i in (0, g.n - 1):
                    clue = "".join("·" if ch.lower() in "aeiou" else ch for ch in clue)
                if idx in g.solved:
                    fg, txt = "g", word
                elif i in g.active_rows():
                    fg, txt = "f", g.entry if g.pos == i else ""
                else:
                    fg, txt, clue = "d", "", "locked"
                if not txt and i in g.active_rows() and g.options["initial"]:
                    txt = word[0]
                bg = "s" if i == g.pos else "t"
                if g.stage == "sort" and g.options["edges"] and 1 < i < g.n - 1:
                    self.put(
                        self.cx - 24,
                        y + i * step,
                        "✓" if abs(idx - g.row_id(i - 1)) == 1 else "×",
                        "m",
                    )
                if i == g.pick:
                    fg, bg = "ink", "a"
                action = ("row", i) if i in g.active_rows() else None
                x = self.cx - min(22, self.cx - 1)
                self.put(
                    x,
                    y + i * step,
                    " " + " ".join(txt.ljust(4, "·")) + " ",
                    fg,
                    bg,
                    True,
                    action,
                )
                if self.cell and self.style == "Pixel art":
                    for j, ch in enumerate(txt):
                        self.put(x + 1 + 2 * j, y + i * step, " ", fg, bg)
                        self.label_image(
                            x + 1 + 2 * j, y + i * step, 0, 0, ch, fg, bg, pixel=True
                        )
                self.put(
                    x + 10,
                    y + i * step,
                    clue,
                    "f" if i == g.pos else "m",
                    action=action,
                )
            if g.stage == "sort":
                self.center(y + g.n * step + 1, "Select two rows to swap", "m")
            elif g.options["keyboard"]:
                self.keyboard(y + g.n * step + 1, step=step)
