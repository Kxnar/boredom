"""Collect dated puzzles and their solutions, newest first."""

import argparse
import os
import html
import re
import sqlite3
import subprocess
import time
from calendar import month_name
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import timedelta
from itertools import pairwise

from . import crossclimb, recorded, unscramble, wordle
from .archive import FIRST, TITLES, database, today

# No verified entry for Crossclimb #13. Some indexes repeat #14 for
# both dates. Leave the gap visible and preserve all later puzzle numbers.
UNAVAILABLE = {("2024-05-13", "ladder")}


def require(ok):
    if not ok:
        raise ValueError("invalid solution")


def parse(kind, day, source):
    # Ignore diagrams, markup, hints and explanations. Never persist page HTML.
    text = re.sub(
        r"<(style|script|svg)\b.*?</\1>", " ", source, flags=re.DOTALL | re.IGNORECASE
    )
    text = " ".join(html.unescape(re.sub("<[^>]*>", " ", text)).split())
    number = (day - FIRST[kind]).days + 1
    heading = f"LinkedIn {TITLES[kind]} {number} answer, {day.day} {month_name[day.month]} {day.year}"
    _, found, text = text.partition(heading)
    require(found and (not text or not text[0].isdigit()))
    if kind in ("link", "ladder", "trails"):
        require(text.startswith(" : ") and " . " in text)
        answer = (
            text.split(" . ", 1)[0]
            .strip()
            .removeprefix(": ")
            .removeprefix("Top to bottom: ")
        )
        # Flag emoji may include non-printing Unicode tag characters.
        answer = re.sub("[\U000e0020-\U000e007f]", "", answer)
        require(
            0 < len(answer) <= 120
            and answer.isprintable()
            and len(answer.split()) <= 18
        )
        if kind == "link":
            require(re.search("[A-Za-z]", answer))
            return answer
        words = answer.split(", ")
        require(
            2 <= len(words) <= 12
            and all(re.fullmatch("[A-Z0-9]{1,18}", w) for w in words)
        )
        require(
            len(set(words)) == len(words) - (kind == "ladder" and words[0] == words[-1])
        )
        if kind == "trails":
            require(sum(map(len, words)) <= 64)
        return words

    dims = re.search(r"(\d+)x(\d+) grid", text)
    require(dims)
    n, height = map(int, dims.groups())
    require(3 <= n <= 16 and n == height)
    if kind == "crowns":
        cols = [int(x) - 1 for x in re.findall(r"Row \d+ 👑 Column (\d+)", text)]
        require(
            sorted(cols) == list(range(n))
            and all(abs(a - b) > 1 for a, b in pairwise(cols))
        )
        return cols
    if kind in ("sudoku", "binary"):
        require(n == 6 or kind == "binary" and n in (4, 8, 10))
        rows = re.findall(rf"Row \d+ ((?:(?:sun|moon|[1-6]) ){{{n}}})", text)
        require(n == len(rows))
        grid = [
            int(x.replace("sun", "1").replace("moon", "2"))
            for row in rows
            for x in row.split()
        ]
        for i in range(n):
            for line in (grid[i * n : i * n + n], grid[i::n]):
                if kind == "binary":
                    require(
                        sorted(line) == [1] * (n // 2) + [2] * (n // 2)
                        and all(len(set(line[j : j + 3])) > 1 for j in range(n - 2))
                    )
                else:
                    require(sorted(line) == [1, 2, 3, 4, 5, 6])
        if kind == "sudoku":
            for i in (0, 3, 12, 15, 24, 27):
                require(len(set(grid[i : i + 3] + grid[i + 6 : i + 9])) == 6)
        return grid

    def cell(row, col):
        require(1 <= row <= n and 1 <= col <= n)
        return (row - 1) * n + col - 1

    if kind == "circuit":
        m = re.search(r"start on 1 at row (\d+), column (\d+), then go ([^.]+)", text)
        require(m)
        route = [cell(int(m[1]), int(m[2]))]
        for direction, count in re.findall(r"(up|down|left|right) (\d+)", m[3]):
            require(int(count) < n)
            for _ in range(int(count)):
                pos = (
                    route[-1] + {"up": -n, "down": n, "left": -1, "right": 1}[direction]
                )
                require(abs(pos - route[-1]) == n or pos // n == route[-1] // n)
                route.append(pos)
        require(sorted(route) == list(range(n * n)))
        return route
    if kind == "patches":
        boxes = []
        cells = []
        for match in re.findall(
            r"(\d+)x(\d+) at rows? (\d+)(?:-\d+)?, cols? (\d+)", text
        ):
            w, h, r, c = map(int, match)
            boxes.append([cell(r, c), cell(r + h - 1, c + w - 1)])
            cells.extend(cell(y, x) for y in range(r, r + h) for x in range(c, c + w))
        require(sorted(cells) == list(range(n * n)))
        return [n, boxes]
    moves = []
    for match in re.findall(
        r"\(row (\d+), column (\d+)\) onto \S+ \(row (\d+), column (\d+)\) makes (\d+)",
        text,
    ):
        r, c, y, x, total = map(int, match)
        require(abs(r - y) + abs(c - x) == 1 and 2 <= total <= 65536)
        moves.append([cell(r, c), cell(y, x), total])
    require(1 <= len(moves) < n * n)
    # Every move consumes one source. Reversing from the final tile must
    # reach the complete set of occupied cells without reusing one.
    occupied = {moves[-1][1]}
    for a, b, _ in reversed(moves):
        require(a not in occupied and b in occupied)
        occupied.add(a)
    return [n, moves]


def fetch(kind, day):
    slug = TITLES[kind].lower().replace(" ", "-")
    number = (day - FIRST[kind]).days + 1
    url = f"https://awa.games/linkedin-games/{slug}/{number}/"
    if kind == "ladder" and day.isoformat() in crossclimb.CORRECTIONS:
        slug = f"{month_name[day.month].lower()}-{day.day}-{day.year}"
        return crossclimb.alternate(
            day, unscramble.download(f"https://answers.today/crossclimb/{slug}")
        )
    page = subprocess.check_output(
        [
            "curl",
            "-q",
            "-fsS",
            "--max-time",
            "15",
            "--max-filesize",
            "500000",
            "-A",
            "boredom-answer-index/1.0",
            url,
        ]
    )
    source = page.decode()
    value = parse(kind, day, source)
    puzzle = recorded.parse(kind, day, value, source)
    if kind == "ladder":
        order_page = unscramble.download(f"https://solve.wiki/crossclimb/{day}/")
        puzzle["order"] = crossclimb.starting_order(day, value, order_page)
    return puzzle


def update(db, through, days=None):
    db.execute(
        "CREATE TABLE IF NOT EXISTS answers(day TEXT,kind TEXT,value TEXT NOT NULL, PRIMARY KEY(day,kind))"
    )
    recorded.prepare(db)
    existing = db.execute("""
        SELECT a.day, a.kind FROM answers a JOIN recorded_boards b USING(day, kind)
        WHERE a.value=b.answers
    """)
    known = set(existing) | UNAVAILABLE
    start = min(FIRST.values())
    if days:
        start = max(start, through - timedelta(days=days - 1))
    failures = added = network_errors = 0
    with ThreadPoolExecutor(max_workers=3) as pool:
        for offset in range((through - start).days + 1):
            day = through - timedelta(days=offset)
            batch = {}
            for kind, first in FIRST.items():
                if first <= day and (day.isoformat(), kind) not in known:
                    batch[kind] = pool.submit(fetch, kind, day)
                    time.sleep(0.2)
            for kind, task in batch.items():
                key = day.isoformat(), kind
                try:
                    value = task.result()
                    network_errors = 0
                    with db:
                        recorded.save(db, key[0], kind, value)
                    added += 1
                except (ValueError, subprocess.CalledProcessError) as exc:
                    print(*key, type(exc).__name__, flush=True)
                    failures += 1
                    if isinstance(exc, subprocess.CalledProcessError):
                        network_errors += 1
                        if network_errors >= 4:
                            raise SystemExit("Source unavailable. Retry later.")
    print(f"{added} solutions added, {failures} missing", flush=True)
    return failures


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--days", type=int, help="only check the latest N days")
    args = parser.parse_args()
    path = database()
    path.parent.mkdir(mode=0o750, parents=True, exist_ok=True)
    with (
        path.with_suffix(".lock").open("w") as lock,
        closing(sqlite3.connect(path)) as db,
    ):
        if os.name == "nt":
            import msvcrt

            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            count = wordle.update(db, today() - timedelta(days=1))
            print(f"{count} historical Wordle dates added", flush=True)
        except (ValueError, subprocess.CalledProcessError) as exc:
            print("Wordle update failed:", type(exc).__name__, flush=True)
        through = today()
        missing = update(db, through, args.days)
        try:
            missing += unscramble.refresh(db, through)
        except (ValueError, subprocess.CalledProcessError) as exc:
            print("Answer cross-check failed:", type(exc).__name__, flush=True)
            missing += 1
        raise SystemExit(bool(missing))
