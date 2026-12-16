"""Dated Five puzzles. Read published answers from the private archive only."""

import re
import subprocess
import threading
from datetime import date, datetime, timedelta

from . import archive
from .games import Game

FIRST = date(2021, 6, 19)
SOURCE = "https://raw.githubusercontent.com/eithan/wordlelist/main/answers.txt"
_DATES_LOCK = threading.Lock()
_DATES_KEY = None
_DATES_CACHE = ()


def parse(text, through):
    records = {}
    for line in text.splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        match = re.fullmatch(
            r"([A-Z]{5}) (\d+)([ab]?) (\d\d/\d\d/\d\d)@?", line.strip()
        )
        if not match:
            raise ValueError("Unrecognised Wordle record")
        answer, number, variant, stamp = match.groups()
        day = datetime.strptime(stamp, "%m/%d/%y").date()
        if (day - FIRST).days != int(number):
            raise ValueError("Wordle number disagrees with date")
        # On a mid-day change use the revised answer regardless of file order.
        if day <= through and (variant == "b" or day not in records):
            records[day] = answer
    if not records:
        raise ValueError("Empty Wordle history")
    return records


def update(db, through):
    db.execute(
        "CREATE TABLE IF NOT EXISTS wordle (day TEXT PRIMARY KEY, answer TEXT NOT NULL)"
    )
    count = db.execute(
        "SELECT COUNT(*) FROM wordle WHERE day <= ?", (through.isoformat(),)
    ).fetchone()[0]
    if count >= (through - FIRST).days + 1:
        return 0
    data = subprocess.check_output(
        ["curl", "-q", "-fsS", "--max-time", "20", "--max-filesize", "500000", SOURCE]
    )
    records = parse(data.decode(), through)
    before = db.total_changes
    with db:
        db.executemany(
            "INSERT OR IGNORE INTO wordle VALUES (?, ?)",
            ((day.isoformat(), word) for day, word in records.items()),
        )
    return db.total_changes - before


def dates():
    global _DATES_KEY, _DATES_CACHE
    today = archive.today().isoformat()
    key = (archive.db_version(), today)
    with _DATES_LOCK:
        if _DATES_KEY == key:
            return list(_DATES_CACHE)
    result = [
        day
        for (day,) in archive.read(
            "SELECT day FROM wordle WHERE day < ? ORDER BY day",
            (today,),
        )
    ]
    with _DATES_LOCK:
        _DATES_KEY = key
        _DATES_CACHE = tuple(result)
    return result


def daily_date(day, seed):
    # A stable selection from past records, independent of later imports.
    # Leave two weeks for archive updates. Never reveal today's NYT answer.
    span = (date.fromisoformat(day) - FIRST).days - 14
    return (FIRST + timedelta(days=int(seed, 16) % span)).isoformat()


def game(day, seed):
    if type(day) is not str or day >= archive.today().isoformat():
        raise ValueError("Unavailable Wordle date")
    rows = archive.read("SELECT answer FROM wordle WHERE day = ?", (day,))
    if not rows or not re.fullmatch("[A-Z]{5}", rows[0][0]):
        raise ValueError("Wordle record unavailable")
    puzzle = Game("five", seed)
    puzzle.answer = rows[0][0]
    puzzle.record_day = day
    puzzle.record_number = (date.fromisoformat(day) - FIRST).days
    return puzzle


def daily(day, seed):
    return game(daily_date(day, seed), seed)
