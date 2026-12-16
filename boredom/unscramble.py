"""Cross-check dated answer facts. Never save page markup or site artwork."""

import html
import json
import re
import subprocess
import time
from calendar import day_name, month_name
from datetime import date

from .archive import FIRST, TITLES

INDEX = "https://unscrambleit.net/linkedin/archive/"


def reference_url(day, kind):
    slug = TITLES[kind].lower().replace(" ", "-")
    return f"{INDEX.removesuffix('archive/')}{slug}-answer/{day}/"


def download(url):
    return subprocess.check_output(
        [
            "curl",
            "-q",
            "-fsS",
            "--max-time",
            "20",
            "--max-filesize",
            "2000000",
            "-A",
            "boredom-answer-index/1.0",
            url,
        ]
    ).decode()


def listings(page, through):
    kinds = {name.lower().replace(" ", "-"): k for k, name in TITLES.items()}
    for slug, stamp in re.findall(
        r'href="/linkedin/([a-z-]+)-answer/(\d{4}-\d{2}-\d{2})/"', page
    ):
        kind = kinds.get(slug)
        if not kind:
            continue
        try:
            day = date.fromisoformat(stamp)
        except ValueError:
            continue
        # The index also advertises games before their launch dates.
        if FIRST[kind] <= day <= through:
            yield stamp, kind


def matches(kind, day, value, page):
    number = (day - FIRST[kind]).days + 1
    label = f"{day_name[day.weekday()]}, {month_name[day.month]} {day.day}, {day.year}"
    title = re.search(r"<title>([^<]+)</title>", page)
    if not (
        title
        and title[1].startswith(f"LinkedIn {TITLES[kind]} Answer ")
        and title[1].endswith(f"No. {number}, {label}")
        and f'rel="canonical" href="{reference_url(day.isoformat(), kind)}"' in page
    ):
        return False
    if kind == "binary":
        return [
            1 if x == "sun" else 2
            for x in re.findall(r'class="ah-sym (sun|moon)"', page)
        ] == value
    if kind == "sudoku":
        solved = page.partition('class="mt-grid mt-solved"')[2].partition("</div>")[0]
        return (
            list(map(int, re.findall(r'class="mt-tile[^"]*">([1-6])<', solved)))
            == value
        )
    if kind == "crowns":
        answer = page.partition('class="ah-answer">')[2].partition("<")[0]
        return [int(x) - 1 for x in re.findall(r"\d+", answer)] == value
    if kind == "link":
        answer = page.partition('class="ah-answer">')[2].partition("</div>")[0]
        return html.unescape(answer).strip().casefold() == value.casefold()
    if kind == "ladder":
        # This source only reports the middle rungs. Either orientation works.
        middle = page.partition('class="ah-answer ladder-line">')[2].partition(
            "</div>"
        )[0]
        words = re.sub("<[^>]+>", "", middle).replace("→", " ").split()
        return bool(words) and words in (value[1:-1], value[-2:0:-1])
    if kind == "trails":
        words = re.findall(r'class="wd-chip"[^>]*>([A-Z0-9]+)<small>', page)
        return sorted(words) == sorted(value)
    if kind == "circuit":
        steps = list(map(int, re.findall(r'<small class="zs">(\d+)</small>', page)))
        return (
            sorted(steps) == list(range(1, len(value) + 1))
            and sorted(range(len(steps)), key=steps.__getitem__) == value
        )
    n, solution = value
    if kind == "patches":
        colors = re.findall(r'class="pt-tile" style="background:(#[0-9a-fA-F]+)"', page)
        if len(colors) != n * n or len(set(colors)) != len(solution):
            return False
        return all(
            colors[i] == colors[a]
            for a, b in solution
            for r in range(a // n, b // n + 1)
            for i in range(r * n + a % n, r * n + b % n + 1)
        )
    if kind == "fusion":
        # Independent merges can happen in a different order.
        moves = re.findall(
            r'class="mstep" data-from="(\d+),(\d+)" data-to="(\d+),(\d+)" data-makes="(\d+)"',
            page,
        )

        def cell(r, c):
            return (int(r) - 1) * n + int(c) - 1

        return sorted(
            [cell(r, c), cell(y, x), int(total)] for r, c, y, x, total in moves
        ) == sorted(solution)
    return False


def refresh(db, through):
    """Index historical references once per day. Retry only missing daily checks."""
    stamp = through.isoformat()
    db.execute("""CREATE TABLE IF NOT EXISTS answer_refs(
        day TEXT, kind TEXT, checked_value TEXT, PRIMARY KEY(day,kind))""")
    pending = dict(
        db.execute(
            """SELECT a.kind, a.value FROM answers a
        LEFT JOIN answer_refs r USING(day,kind)
        WHERE a.day=? AND r.checked_value IS NOT a.value""",
            (stamp,),
        )
    )
    if not pending:
        return 0
    entries = set(listings(download(INDEX), through))
    if not entries:
        raise ValueError("empty answer index")
    with db:
        db.executemany(
            "INSERT OR IGNORE INTO answer_refs(day,kind) VALUES(?,?)", entries
        )
    checked = 0
    for kind, raw in pending.items():
        if (stamp, kind) not in entries:
            continue
        time.sleep(0.3)
        try:
            page = download(reference_url(stamp, kind))
        except (subprocess.CalledProcessError, UnicodeError):
            print(stamp, kind, "reference unavailable", flush=True)
            continue
        if matches(kind, through, json.loads(raw), page):
            with db:
                db.execute(
                    "UPDATE answer_refs SET checked_value=? WHERE day=? AND kind=?",
                    (raw, stamp, kind),
                )
            checked += 1
        else:
            print(stamp, kind, "could not confirm answer", flush=True)
    print(f"Cross-check: {checked}/{len(pending)} new answers confirmed", flush=True)
    return len(pending) - checked
