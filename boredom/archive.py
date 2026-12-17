"""Dated, local solution facts. Readers never contact a puzzle site."""

import atexit
import json
import os
import sqlite3
import threading
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from .supplied import BOARDS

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


_ROOT = Path(__file__).resolve().parents[1]
if _ROOT.is_file():
    _ROOT = _ROOT.parent
_DEFAULT_DB = (_ROOT / ".archive/answers.db").resolve()
_CACHE_LOCK = threading.Lock()
_CONN = None
_CONN_META = None
_CACHE_KEY = None
_CONFIRMED_CACHE = {}
_CALENDAR_CACHE = {}
_LOOKUP_CACHE = {}


def _close_conn():
    global _CONN, _CONN_META
    with _CACHE_LOCK:
        if _CONN is not None:
            _CONN.close()
            _CONN = None
            _CONN_META = None


atexit.register(_close_conn)


def database():
    # The SSH child has a throwaway working directory. Locate local storage
    # beside the zipapp or the source package, identically for both clients.
    override = os.environ.get("BOREDOM_HISTORY")
    if not override:
        return _DEFAULT_DB
    return Path(override).resolve()


def _connection_locked():
    global _CONN, _CONN_META
    path = database()
    try:
        st = path.stat()
    except OSError:
        if _CONN is not None:
            _CONN.close()
            _CONN = None
            _CONN_META = None
        return None, (str(path), None)
    meta = (str(path), st.st_dev, st.st_ino)
    if _CONN is None or _CONN_META != meta:
        if _CONN is not None:
            _CONN.close()
        _CONN = sqlite3.connect(
            path.as_uri() + "?mode=ro", uri=True, check_same_thread=False
        )
        _CONN_META = meta
    try:
        version = _CONN.execute("PRAGMA data_version").fetchone()[0]
    except sqlite3.OperationalError:
        _CONN.close()
        _CONN = None
        _CONN_META = None
        return None, (str(path), None)
    return _CONN, (*meta, version, st.st_mtime_ns, st.st_size)


def db_version():
    with _CACHE_LOCK:
        _, key = _connection_locked()
        return key


def _sync_cache(key):
    global _CACHE_KEY
    if _CACHE_KEY != key:
        _CONFIRMED_CACHE.clear()
        _CALENDAR_CACHE.clear()
        _LOOKUP_CACHE.clear()
        _CACHE_KEY = key


def read(query, args):
    try:
        with _CACHE_LOCK:
            conn, _ = _connection_locked()
            if conn is None:
                return []
            return conn.execute(query, args).fetchall()
    except sqlite3.OperationalError:
        return []


def confirmed(day):
    key = db_version()
    with _CACHE_LOCK:
        _sync_cache(key)
        cached = _CONFIRMED_CACHE.get(day)
        if cached is not None:
            return list(cached)
    result = [
        kind
        for (kind,) in read(
            """SELECT a.kind FROM answers a JOIN answer_refs r USING(day,kind)
           JOIN recorded_boards b ON b.day=a.day AND b.kind=a.kind AND b.answers=a.value
           WHERE a.day=? AND a.value=r.checked_value ORDER BY a.kind""",
            (day,),
        )
    ]
    with _CACHE_LOCK:
        if _CACHE_KEY == key:
            _CONFIRMED_CACHE[day] = tuple(result)
    return result


def calendar_days():
    stamp = today().isoformat()
    key = db_version()
    with _CACHE_LOCK:
        _sync_cache(key)
        cached = _CALENDAR_CACHE.get(stamp)
        if cached is not None:
            return {day: list(kinds) for day, kinds in cached.items()}
    days = {}
    for day, kind in read(
        """SELECT a.day, a.kind FROM answers a JOIN recorded_boards b USING(day,kind)
           WHERE a.value=b.answers AND a.day < ? ORDER BY a.day""",
        (stamp,),
    ):
        days.setdefault(day, []).append(kind)
    for kind in confirmed(stamp):
        days.setdefault(stamp, []).append(kind)
    for day, boards in BOARDS.items():
        if day <= stamp:
            kinds = days.setdefault(day, [])
            kinds.extend(k for k in boards if k not in kinds)
    with _CACHE_LOCK:
        if _CACHE_KEY == key:
            _CALENDAR_CACHE[stamp] = {day: tuple(kinds) for day, kinds in days.items()}
    return days


def lookup(day, kind):
    stamp = today().isoformat()
    if kind not in SCHEDULE or type(day) is not str or day > stamp:
        return None
    # Supplied boards take precedence even after the Pacific date changes.
    if kind in BOARDS.get(day, {}):
        return BOARDS[day][kind]
    key = db_version()
    cache_id = (stamp, day, kind)
    with _CACHE_LOCK:
        _sync_cache(key)
        if cache_id in _LOOKUP_CACHE:
            return _LOOKUP_CACHE[cache_id]
    query = """SELECT b.puzzle FROM answers a JOIN recorded_boards b USING(day,kind)
               WHERE a.day=? AND a.kind=? AND a.value=b.answers"""
    if day == stamp:
        query += """ AND EXISTS (SELECT 1 FROM answer_refs r WHERE r.day=a.day
                    AND r.kind=a.kind AND r.checked_value=a.value)"""
    rows = read(query, (day, kind))
    value = json.loads(rows[0][0]) if rows else None
    with _CACHE_LOCK:
        if _CACHE_KEY == key:
            if len(_LOOKUP_CACHE) > 256:
                _LOOKUP_CACHE.clear()
            _LOOKUP_CACHE[cache_id] = value
    return value
