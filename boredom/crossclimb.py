"""Read dated Crossclimb clues without changing the daily answer-check format."""

import html
import re
from itertools import pairwise

from .archive import FIRST


def clean(text):
    if not isinstance(text, str):
        raise ValueError("missing clue")
    text = " ".join(re.sub(r"</?(?:em|i|b)>", "", text).split())
    # Some transcripts include both italic and emphasized copies of one clue.
    left, sep, right = text.partition(" / ")
    if sep and left == right:
        text = left
    if not text or len(text) > 600 or not text.isprintable():
        raise ValueError("invalid clue")
    return text


def board(words, middle, final, order=None):
    if not (
        3 <= len(words) <= 12
        and len(set(words)) == len(words) - (words[0] == words[-1])
        and all(re.fullmatch("[A-Z0-9]{1,18}", word) for word in words)
        and all(
            len(a) == len(b) and sum(x != y for x, y in zip(a, b)) == 1
            for a, b in pairwise(words)
        )
        and len(middle) == len(words) - 2
    ):
        raise ValueError("invalid ladder")
    if order is not None and sorted(order) != sorted(words[1:-1]):
        raise ValueError("invalid clue order")
    final = clean(final)
    return {
        "rungs": [
            list(pair) for pair in zip(words, [final, *map(clean, middle), final])
        ],
        "order": [words.index(word) for word in order] if order else None,
    }


# These two AWA entries have no clues and a different ladder. Use the complete
# dated transcript, with the answer sets independently checked against solve.wiki.
CORRECTIONS = {
    "2025-07-20": (
        "HUNT PUNT PINT PINK PUNK PUCK PECK",
        "HUNT PUNT PINT PINK PICK PUCK PECK",
    ),
    "2025-10-19": (
        "CLING SLING STING STINK SLINK SLICK STICK",
        "SILLY FILLY FILLS FILES FIXES FAXES FACES",
    ),
}


def alternate(day, page):
    stamp = day.isoformat()
    words = CORRECTIONS[stamp][1].split()
    number = (day - FIRST["ladder"]).days + 1
    if f"Puzzle #{number} " not in page or f'"datePublished":"{stamp}"' not in page:
        raise ValueError("wrong transcript date")
    clues = [
        html.unescape(c)
        for c in re.findall(r'class="atx-cluetext">([^<]+)</div>', page)
    ]
    order = [
        "".join(re.findall(r'class="atx-mt">([A-Z0-9])<', row))
        for row in re.findall(r'<div class="atx-clue">(.*?)</button>', page, re.S)
    ]
    ladder = [
        "".join(re.findall(r'class="atx-tile[^"]*">([A-Z0-9])<', row))
        for row in re.findall(r'<div class="atx-rung[^"]*">(.*?)</div>', page, re.S)
    ]
    if (
        ladder != words
        or len(clues) != len(words) - 1
        or sorted(order) != sorted(words[1:-1])
    ):
        raise ValueError("incomplete transcript")
    return board(words, [clues[order.index(w)] for w in words[1:-1]], clues[-1], order)


def starting_order(day, words, page):
    """Solve.wiki lists the unsorted rungs between the two ends."""
    number = (day - FIRST["ladder"]).days + 1
    match = re.search(
        rf"The Crossclimb #{number} solution sequence for [^<>]+? is: ([A-Za-z0-9, ]+)\.",
        page,
    )
    if not match or f'"datePublished":"{day.isoformat()}T' not in page:
        raise ValueError("missing starting order")
    rows = match[1].upper().split(", ")
    if sorted(rows[1:-1]) != sorted(words[1:-1]) or sorted(
        [rows[0], rows[-1]]
    ) != sorted([words[0], words[-1]]):
        raise ValueError("starting order disagrees with ladder")
    return [words.index(w) for w in rows[1:-1]]
