"""Dated, local solution facts. Readers never contact a puzzle site."""

import json
import os
import sqlite3
from contextlib import closing
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

# First numbered release, in Pacific time.
SCHEDULE = {
    "binary": ("Tango", "2024-10-08"),
    "crowns": ("Queens", "2024-05-01"),
    "circuit": ("Zip", "2025-03-18"),
    "patches": ("Patches", "2026-03-18"),
    "sudoku": ("Mini Sudoku", "2025-08-12"),
    "fusion": ("Sumbreak", "2026-11-18"),
    "trails": ("Wend", "2026-06-09"),
    "ladder": ("Crossclimb", "2024-05-01"),
    "link": ("Pinpoint", "2024-05-01"),
}
TITLES = {k: v[0] for k, v in SCHEDULE.items()}
FIRST = {k: date.fromisoformat(v[1]) for k, v in SCHEDULE.items()}


def today():
    return datetime.now(ZoneInfo("America/Los_Angeles")).date()


def database():
    # The SSH child has a throwaway working directory. Locate local storage
    # beside the zipapp or the source package, identically for both clients.
    root = Path(__file__).resolve().parents[1]
    if root.is_file():
        root = root.parent
    return Path(
        os.environ.get("BOREDOM_HISTORY", root / ".archive/answers.db")
    ).resolve()


def read(query, args):
    try:
        with closing(sqlite3.connect(database().as_uri() + "?mode=ro", uri=True)) as db:
            return db.execute(query, args).fetchall()
    except sqlite3.OperationalError:
        return []


def calendar_days():
    days = {}
    for day, kind in read(
        "SELECT day, kind FROM answers WHERE day < ? ORDER BY day",
        (today().isoformat(),),
    ):
        days.setdefault(day, []).append(kind)
    return days


def lookup(day, kind):
    if kind not in SCHEDULE or type(day) is not str or day >= today().isoformat():
        return None
    rows = read("SELECT value FROM answers WHERE day=? AND kind=?", (day, kind))
    return json.loads(rows[0][0]) if rows else None
