"""Validate dated starting positions against the independently parsed solution."""

import json
import re
from itertools import pairwise

from . import crossclimb, puzzles as p
from .archive import FIRST, TITLES


def require(ok):
    if not ok:
        raise ValueError("invalid archived board")


def parse(kind, day, answer, source):
    match = re.search(r'<script type="application/json">(.*?)</script>', source, re.S)
    require(match)
    return decode(kind, day, answer, json.loads(match[1]))


def decode(kind, day, answer, data):
    try:
        require(
            data["name"] == TITLES[kind]
            and data["date"] == day.isoformat()
            and data["number"] == (day - FIRST[kind]).days + 1
        )
        if kind == "ladder":
            require(data["answer"]["words"] == answer)
            return crossclimb.board(
                answer, data["board"]["clues"], data["board"]["finalClue"]
            )
        n = data["grid"]["rows"]
        require(n == data["grid"]["cols"] and 3 <= n <= 16)
        start = position(kind, n, answer, data["board"], data["answer"])
        return {"size": n, "answer": answer, **start}
    except (KeyError, TypeError, IndexError, AttributeError) as exc:
        raise ValueError("incomplete archived board") from exc


def position(kind, n, answer, board, solved):
    def adjacent(a, b):
        return 0 <= a < n * n and b in p.neighbors(a, n)

    if kind == "link":
        require(
            re.sub("[\U000e0020-\U000e007f]", "", solved["category"]) == answer
            and len(board["clues"]) == 5
        )
        return {"clues": [crossclimb.clean(c) for c in board["clues"]]}
    if kind == "crowns":
        regions = board["regions"]
        require(len(regions) == n * n and len(set(regions)) == n)
        ids = {v: i for i, v in enumerate(dict.fromkeys(regions))}
        queens = [r * n + c for r, c in enumerate(answer)]
        require(
            queens == sorted(solved["queens"])
            and len({regions[i] for i in queens}) == n
        )
        return {"regions": [ids[v] for v in regions]}
    if kind in ("binary", "sudoku"):
        symbols = ".SM" if kind == "binary" else ".123456"
        cells = [symbols.index(c) for c in board["givens"]]
        require(
            len(cells) == n * n
            and 0 in cells
            and [symbols.index(c) for c in solved["cells"]] == answer
            and all(not v or answer[i] == v for i, v in enumerate(cells))
        )
        links = []
        if kind == "binary":
            for code in board["constraints"]:
                require(re.fullmatch(r"\d+[rd][=x]", code))
                i = int(code[:-2])
                j = i + (1 if code[-2] == "r" else n)
                same = code[-1] == "="
                require(adjacent(i, j) and (answer[i] == answer[j]) == same)
                links.append([i, j, same])
        else:
            require(board["box"] == {"cols": 3, "rows": 2})
        return {"cells": cells, "links": links}
    if kind == "circuit":
        numbers = board["numbers"]
        require(
            len(answer) == n * n
            and numbers[0] == answer[0]
            and numbers[-1] == answer[-1]
            and [i for i in answer if i in numbers] == numbers
        )
        route = {p.edge(a, b) for a, b in pairwise(answer)}
        walls = [
            [i, i + step]
            for axis, step in (("wallsX", 1), ("wallsY", n))
            for i in board[axis]
        ]
        require(all(adjacent(a, b) and p.edge(a, b) not in route for a, b in walls))
        return {"numbers": numbers, "walls": walls}
    if kind == "trails":
        letters = board["letters"]
        paths = solved["words"]
        require(
            len(letters) == n * n
            and sorted(i for path in paths for i in path)
            == [i for i, c in enumerate(letters) if c != "."]
        )
        require(all(adjacent(a, b) for path in paths for a, b in pairwise(path)))
        require(
            sorted("".join(letters[i] for i in path) for path in paths)
            == sorted(answer)
        )
        return {
            "paths": paths,
            "rows": [letters[i : i + n].replace(".", "·") for i in range(0, n * n, n)],
        }
    require(answer[0] == n)
    if kind == "patches":
        marks = {"any": "", "square": "=", "wide": ">", "tall": "^"}
        labels = [[i, area, marks[shape]] for i, shape, area in board["clues"]]
        require(len(labels) == len(answer[1]))
        for a, b in answer[1]:
            box = p.rectangle(a, b, n)
            matches = [(area, mark) for i, area, mark in labels if i in box]
            require(len(matches) == 1)
            area, mark = matches[0]
            require(
                (area is None or area == len(box))
                and (not mark or mark == p.shape(box, n))
            )
        return {"labels": labels}
    require(kind == "fusion")
    cells = [p.fusion_tile(c) for c in board["cells"]]
    trial = cells.copy()
    require(len(cells) == n * n and sum(map(bool, cells)) == len(answer[1]) + 1)
    for a, b, total in answer[1]:
        require(adjacent(a, b) and p.merge_result(trial[a], trial[b]) == total)
        trial[a], trial[b] = 0, total
    return {"cells": cells}


def prepare(db):
    db.execute("""CREATE TABLE IF NOT EXISTS recorded_boards(
        day TEXT, kind TEXT, answers TEXT NOT NULL, puzzle TEXT NOT NULL,
        PRIMARY KEY(day,kind))""")


def save(db, stamp, kind, puzzle):
    words = (
        [word for word, _ in puzzle["rungs"]] if kind == "ladder" else puzzle["answer"]
    )
    if kind == "ladder":
        require(sorted(puzzle["order"] or []) == list(range(1, len(words) - 1)))
    raw = json.dumps(words)
    key = stamp, kind
    row = db.execute("SELECT value FROM answers WHERE day=? AND kind=?", key).fetchone()
    if row and json.loads(row[0]) != words:
        old, new = crossclimb.CORRECTIONS.get(stamp, ("", ""))
        require(
            kind == "ladder"
            and json.loads(row[0]) == old.split()
            and words == new.split()
        )
        db.execute("UPDATE answers SET value=? WHERE day=? AND kind=?", (raw, *key))
    elif row:
        raw = row[0]
    else:
        db.execute("INSERT INTO answers VALUES(?,?,?)", (*key, raw))
    db.execute(
        "INSERT OR REPLACE INTO recorded_boards VALUES(?,?,?,?)",
        (*key, raw, json.dumps(puzzle)),
    )
