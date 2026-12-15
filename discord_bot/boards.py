"""Small, fixed-width boards for Discord's desktop and mobile clients."""

import re
from datetime import timedelta

from boredom import wordle
from boredom.games import GAMES, Game
from boredom.puzzles import feedback, patch_label, square
from boredom.remix import WORDS
from boredom.settings import PUBLIC

TITLES = {kind: GAMES[kind][0] for kind in PUBLIC}
TILES = "⬛🟨🟩"
HELP = {
    **WORDS,
    "trails": "Trace words horizontally or vertically. Use A1 B1 B2 for a path. Lowercase letters are used.",
    "binary": "Equal 1s and 2s per line. No triples. = same, × opposite, * fixed. Use A1=2 B1=1 or 0 to erase.",
    "crowns": "One crown (+) per letter, row and column. No touching. A1 places a crown, B2=x marks, C3=0 clears.",
    "circuit": "Cover every cell in checkpoint order. Avoid walls. @ is your head. Enter directions like RDDLU.",
    "patches": "Match each number's area and outline (▭ wide, ▯ tall, □ square). Enter A1:B3 or A1 to remove.",
    "sudoku": "Use 1–6 once per row, column and box. * fixed. Enter A1=4 C3=6 or 0 to erase.",
    "fusion": "Merge matching neighbours or use ×2. Enter A1:B1 to move the first tile onto the second. Finish with one.",
    "five": "Guess a five-letter word. 🟩 right spot · 🟨 wrong spot · ⬛ absent. Six guesses.",
}


def moves(game, text):
    """Accept coordinates or a compact path. Never evaluate user input as code."""
    kind, n = game.kind, game.n
    text = text.strip().upper()
    game.note = ""
    invalid = "Check the move format below."
    if kind in WORDS:
        game.guess(text)
        return
    if kind == "five":
        if not re.fullmatch("[A-Z]{5}", text):
            game.note = "Enter five letters."
            return
        game.entry = text
        game.submit()
        return
    if kind == "circuit":
        path = "".join(text.split())
        if not re.fullmatch("[UDLR]+", path):
            game.note = invalid
            return
        for step in path:
            head = game.path[-1]
            game.key({"U": "up", "D": "down", "L": "left", "R": "right"}[step])
            if game.done or game.note:
                break
            if head == game.path[-1]:
                game.note = "Edge of board"
                break
        return

    def cell(coord):
        col, row = ord(coord[0]) - 65, int(coord[1:]) - 1
        if not (0 <= col < n and 0 <= row < n):
            raise ValueError
        return row * n + col

    for token in text.replace(",", " ").split():
        try:
            if kind == "trails":
                if not re.fullmatch("[A-H][1-8]", token):
                    raise ValueError
                game.cell(cell(token))
            elif kind in ("binary", "sudoku", "crowns"):
                match = re.fullmatch(r"([A-P](?:1[0-6]|[1-9]))(?:=([0-6X]))?", token)
                if not match:
                    raise ValueError
                coord, digit = match.groups()
                if kind == "crowns":
                    digit = {None: "2", "X": "1"}.get(digit, digit)
                if (
                    not digit
                    or digit == "X"
                    or int(digit) > (n if kind == "sudoku" else 2)
                ):
                    raise ValueError
                game.set_cell(cell(coord), int(digit))
            else:
                if not re.fullmatch(
                    r"[A-P](?:1[0-6]|[1-9])(?::[A-P](?:1[0-6]|[1-9]))?", token
                ):
                    raise ValueError
                pair = list(map(cell, token.split(":")))
                if len(pair) == 1:
                    if kind != "patches" or not any(
                        pair[0] in box for box in game.pieces
                    ):
                        raise ValueError
                elif (
                    kind == "patches"
                    and any(pair[0] in box for box in game.pieces)
                    or kind == "fusion"
                    and (not game.board[pair[0]] or pair[0] == pair[1])
                ):
                    raise ValueError
                for pos in pair:
                    game.cell(pos)
                game.pick = None
        except ValueError:
            game.note = invalid
        if game.done or game.note:
            break


def grid(g):
    if g.kind in WORDS:
        return "```\n" + "\n".join(g.prompt()).replace("`", "’") + "\n```"
    if g.kind == "five":
        rows = [
            " ".join(TILES[v] for v in feedback(g.answer, w)) + f"  `{w}`"
            for w in g.guesses
        ]
        return "\n".join(rows + ["⬜ ⬜ ⬜ ⬜ ⬜"] * (g.attempts - len(rows)))

    n = g.n
    pieces = {
        i: chr(65 + j)
        for j, piece in enumerate(getattr(g, "pieces", []))
        for i in piece
    }
    errors = g.errors()

    def label(i):
        v = g.board[i]
        if g.kind == "trails":
            if i in g.path:
                return f"[{v}]"
            return v.lower() if any(i in path for path in g.found) else v
        if g.kind == "crowns":
            return chr(65 + g.regions[i]) + (".x+"[v]) + ("!" if i in errors else "")
        if g.kind == "patches":
            if i in pieces:
                return pieces[i]
            return patch_label(g.labels[i]) if i in g.labels else "·"
        if g.kind == "circuit":
            if i == g.path[-1]:
                return "@"
            return "•" if i in g.path else str(g.labels.get(i, "·"))
        if g.kind == "fusion":
            return "×2" if v == -1 else str(v or "·")
        return (
            ("*" if i in g.fixed else "") + str(v or "·") + ("!" if i in errors else "")
        )

    def border(i, delta):
        edge = (i, i + delta)
        if edge in g.links:
            return "=" if g.links[edge] else "×"
        if g.kind == "circuit" and edge in g.walls:
            return "│" if delta == 1 else "─"
        if g.kind == "sudoku" and (i % n == 2 if delta == 1 else i // n % 2 == 1):
            return "│" if delta == 1 else "─"
        return " "

    digits = len(str(n))
    lines = [" " * (digits + 1) + " ".join(chr(65 + col).center(3) for col in range(n))]
    for row in range(n):
        cells = range(row * n, (row + 1) * n)
        lines.append(
            f"{row + 1:>{digits}} "
            + "".join(
                label(i).center(3) + (border(i, 1) if i % n < n - 1 else "")
                for i in cells
            )
        )
        if row < n - 1:
            edges = " ".join(
                (border(i, n) * 3 if border(i, n) == "─" else border(i, n).center(3))
                for i in cells
            )
            if edges.strip():
                lines.append(" " * (digits + 1) + edges)
    if g.kind == "trails":
        found = g.found_words()
        lines.append("  ".join(w if w in found else "·" * len(w) for w in g.words))
    return "```\n" + "\n".join(lines) + "\n```"


def yesterday(kind, now, daily_seed):
    # Yesterday's SSH sessions may still be in progress for one hour.
    if now.hour < 1:
        return "Yesterday's solutions unlock at 01:00 UTC after the last ranked sessions close."
    day = (now.date() - timedelta(days=1)).isoformat()
    seed = daily_seed(day)
    if kind == "five":
        try:
            g = wordle.daily(day, seed)
        except ValueError:
            return "The historical answer is unavailable. Refresh the puzzle archive."
    else:
        g = Game(kind, seed)

    def coord(i):
        return square(i, g.n)

    if kind == "five":
        answer = f"||{g.answer}||"
    elif kind == "fusion":
        answer = " → ".join(f"{coord(a)}:{coord(b)}" for a, b in g.solution)
    elif kind == "circuit":
        answer = " → ".join(map(coord, g.solution))
    elif kind == "patches":
        answer = "  ".join(f"{coord(min(b))}:{coord(max(b))}" for b in g.solution)
    else:
        if kind == "crowns":
            for i in g.solution:
                g.board[i] = 2
        else:
            g.board = list(g.solution)
        answer = grid(g)
    return f"**{TITLES[kind]} · {day} UTC** · one solution\n{answer}"
