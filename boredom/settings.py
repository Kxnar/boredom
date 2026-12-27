"""Game preferences and the small, versioned portion of a seed that sets the puzzle."""

import json
import re
from functools import lru_cache
from itertools import product
from os import environ
from pathlib import Path

PATH = (
    Path(environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    / "boredom"
    / "games.json"
)
BASE = re.compile("[a-z0-9][a-z0-9_-]{0,23}")
# Preserve the original profile codes even when UI ordering changes.
SEED_SIZES = {
    "binary": (6, 4, 8, 10),
    "crowns": (7, 5, 6, 8),
    "circuit": (6, 4, 5, 7, 8),
    "patches": (6, 4, 5, 7, 8),
    "sudoku": (6, 4, 9),
    "fusion": (4, 3, 5),
    "trails": (5, 4, 6),
    "ladder": (7, 5, 9),
    "five": (5, 4, 6),
    "link": (5, 3, 4),
}
SIZES = {k: tuple(sorted(v)) for k, v in SEED_SIZES.items()}
SEED_ATTEMPTS = (6, 4, 5, 7, 8)
PUBLIC = tuple(k for k in SIZES if k not in ("trails", "ladder", "link"))
PUZZLE = ("size", "difficulty", "attempts")
LEVELS = ("Easy", "Hard")
ON = (True, False)
OFF = (False, True)
RULE_HELP = {
    "binary": "Hard removes clues and rates forced moves.",
    "sudoku": "Hard favours longer chains of deductions.",
    "crowns": "Hard favours fewer obvious placements.",
    "circuit": "Hard adds bends and fewer checkpoints.",
    "patches": "Hard hides redundant shape clues.",
    "fusion": "Hard fills the board and removes the doubler.",
    "trails": "Hard favours more turns and shared letters.",
    "ladder": "Hard masks vowels in the end clues.",
    "five": "Hard requires using previous hits.",
    "link": "Hard keeps the same clues and letter count as Easy.",
}


@lru_cache
def fields(kind):
    title = {"ladder": "Ladder rows", "five": "Word length", "link": "Clues"}.get(
        kind, "Board size"
    )
    rows = [("difficulty", "Difficulty", LEVELS), ("size", title, SIZES[kind])]
    if kind == "five":
        rows.append(("attempts", "Guesses", tuple(sorted(SEED_ATTEMPTS))))
    if kind in ("binary", "crowns", "sudoku", "trails"):
        rows.append(
            (
                "hold",
                "Hold keys to paint" if kind != "trails" else "Hold Space to trace",
                ON,
            )
        )
    if kind in ("binary", "crowns", "sudoku"):
        rows.extend(
            [
                ("auto", "Validate when filled", ON),
                ("reverse", "Reverse click order", OFF),
                ("paint", "Paint by dragging", ON),
                ("empty", "Paint empty cells only", OFF),
            ]
        )
    rows += {
        "binary": [
            ("triples", "Highlight triples", ON),
            ("balance", "Highlight excess symbols", ON),
            ("relations", "Highlight = and × errors", ON),
            ("counts", "Remaining per row and column", OFF),
        ],
        "sudoku": [
            ("conflicts", "Highlight conflicts", OFF),
            ("peers", "Highlight row and column", OFF),
            ("matches", "Highlight matching digits", OFF),
            ("notes", "Pencil mode", OFF),
            ("prune", "Erase related notes", OFF),
        ],
        "crowns": [
            ("conflicts", "Highlight conflicts", ON),
            ("exclude", "Auto-cross attacked cells", OFF),
            ("regions", "Label regions", OFF),
            ("contrast", "Region colours", ("Vivid", "Pastel")),
        ],
        "patches": [
            ("preview", "Preview rectangle", ON),
            ("area", "Show selection area", ON),
            ("fill", "Colour completed boxes", ON),
        ],
        "circuit": [
            ("trim", "Trim path on revisit", ON),
            ("dots", "Show empty dots", ON),
            ("next", "Highlight next checkpoint", OFF),
        ],
        "trails": [
            ("starts", "Show first letters", OFF),
            ("trace", "Show current word", ON),
            ("trim", "Trim path on revisit", ON),
        ],
        "fusion": [
            ("dead", "Warn if no moves remain", ON),
            ("targets", "Highlight legal targets", OFF),
            ("colours", "Colour by value", ON),
        ],
        "ladder": [
            ("keyboard", "Show keyboard", ON),
            ("initial", "Reveal first letters", OFF),
            ("edges", "Mark valid neighbours", OFF),
        ],
        "five": [
            ("keyboard", "Show keyboard", ON),
            ("keymarks", "Colour keyboard", ON),
            ("brackets", "Bracket misplaced letters", ON),
            ("repeat", "Allow repeated guesses", ON),
        ],
        "link": [("keyboard", "Show keyboard", ON)],
    }[kind]
    if kind not in ("five", "ladder", "link"):
        rows.extend(
            [
                ("coords", "Board coordinates", OFF),
                ("scale", "Tile size", ("Auto", "Compact", "Medium", "Large")),
            ]
        )
    if kind in ("binary", "crowns"):
        rows.append(
            (
                "pieces",
                "Piece set",
                ("General", "Sky", "Tiles", "Digits", "Ink", "X / O"),
            )
        )
    rows.append(("style", "Rendering", ("General", "Text", "Pixel art")))
    rows.extend(
        [("timer", "Show play timer", OFF), ("controls", "Show control bar", ON)]
    )
    return rows


def defaults(kind):
    values = {key: choices[0] for key, _, choices in fields(kind)}
    values.update(profiles(kind)[0])
    return values


def preferences():
    result = {k: defaults(k) for k in PUBLIC}
    try:
        data = json.loads(PATH.read_text())
        for k in PUBLIC:
            for key, _, choices in fields(k):
                value = data.get(k, {}).get(key)
                if type(value) is type(choices[0]) and value in choices:
                    result[k][key] = value
    except (AttributeError, ValueError, OSError):
        pass
    return result


def save(kind, values):
    data = preferences()
    data[kind] = values
    PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2) + "\n")
    tmp.replace(PATH)


@lru_cache
def profiles(kind):
    keys = {"difficulty": LEVELS, "size": SEED_SIZES[kind]}
    if kind == "five":
        keys["attempts"] = SEED_ATTEMPTS
    return [dict(zip(keys, vals)) for vals in product(*keys.values())]


DIGITS = "0123456789abcdefghijklmnopqrstuvwxyz"


def token(seed, settings):
    # One base36 digit per visible game. Zero is the historical Easy layout.
    suffix = ""
    for k in PUBLIC:
        values = {key: v for key, v in settings[k].items() if key in PUZZLE}
        suffix += DIGITS[profiles(k).index(values)]
    return seed + ("." + suffix if suffix.strip("0") else "")


def load_token(code, settings):
    base, sep, suffix = code.lower().partition(".")
    # Older seeds put Word Trails and Ladder between Fusion and Five.
    if len(suffix) == 9:
        suffix = suffix[:6] + suffix[8:]
    if not BASE.fullmatch(base) or (sep and len(suffix) != len(PUBLIC)):
        raise ValueError("Invalid seed or board settings")
    result = {}
    for k, c in zip(PUBLIC, suffix or "0" * len(PUBLIC)):
        options = profiles(k)
        if c not in DIGITS[: len(options)]:
            raise ValueError("Invalid board settings")
        result[k] = settings[k] | options[DIGITS.index(c)]
    return base, result
