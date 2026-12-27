"""Independent reference solver and verification suite for boredom puzzles.

Shares zero solver, deduction, or rule-helper code with ``boredom/puzzles.py``
or ``boredom/hints.py``. Word lists and game data files are loaded directly
from ``boredom/data/``.
"""

from __future__ import annotations

import argparse
import json
import math
import platform
import statistics
import sys
import time
from collections import Counter, deque
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path

from boredom.games import Game, category_match
from boredom.settings import LEVELS, SIZES

DATA_DIR = Path(__file__).resolve().parent / "boredom" / "data"

ALL_GAMES = (
    "binary",
    "sudoku",
    "crowns",
    "patches",
    "circuit",
    "fusion",
    "trails",
    "ladder",
    "five",
    "link",
)

# Default seed counts for full verification: 200 for fast modes, 30-100 for
# slower generator/solver modes so a full run completes in ~1-2 minutes.
DEFAULT_SEEDS: dict[tuple[str, int, str], int] = {
    ("binary", 4, "Easy"): 200,
    ("binary", 4, "Hard"): 200,
    ("binary", 6, "Easy"): 200,
    ("binary", 6, "Hard"): 200,
    ("binary", 8, "Easy"): 100,
    ("binary", 8, "Hard"): 60,
    ("binary", 10, "Easy"): 50,
    ("binary", 10, "Hard"): 30,
    ("sudoku", 4, "Easy"): 200,
    ("sudoku", 4, "Hard"): 200,
    ("sudoku", 6, "Easy"): 200,
    ("sudoku", 6, "Hard"): 100,
    ("sudoku", 9, "Easy"): 50,
    ("sudoku", 9, "Hard"): 30,
    ("crowns", 5, "Easy"): 200,
    ("crowns", 5, "Hard"): 200,
    ("crowns", 6, "Easy"): 200,
    ("crowns", 6, "Hard"): 100,
    ("crowns", 7, "Easy"): 100,
    ("crowns", 7, "Hard"): 40,
    ("crowns", 8, "Easy"): 40,
    ("crowns", 8, "Hard"): 30,
    ("patches", 4, "Easy"): 250,
    ("patches", 4, "Hard"): 200,
    ("patches", 5, "Easy"): 250,
    ("patches", 5, "Hard"): 150,
    ("patches", 6, "Easy"): 250,
    ("patches", 6, "Hard"): 100,
    ("patches", 7, "Easy"): 250,
    ("patches", 7, "Hard"): 60,
    ("patches", 8, "Easy"): 250,
    ("patches", 8, "Hard"): 40,
    ("circuit", 4, "Easy"): 200,
    ("circuit", 4, "Hard"): 200,
    ("circuit", 5, "Easy"): 200,
    ("circuit", 5, "Hard"): 200,
    ("circuit", 6, "Easy"): 200,
    ("circuit", 6, "Hard"): 150,
    ("circuit", 7, "Easy"): 80,
    ("circuit", 7, "Hard"): 60,
    ("circuit", 8, "Easy"): 50,
    ("circuit", 8, "Hard"): 40,
    ("fusion", 3, "Easy"): 200,
    ("fusion", 3, "Hard"): 200,
    ("fusion", 4, "Easy"): 200,
    ("fusion", 4, "Hard"): 100,
    ("fusion", 5, "Easy"): 60,
    ("fusion", 5, "Hard"): 35,
    ("trails", 4, "Easy"): 200,
    ("trails", 4, "Hard"): 200,
    ("trails", 5, "Easy"): 200,
    ("trails", 5, "Hard"): 150,
    ("trails", 6, "Easy"): 150,
    ("trails", 6, "Hard"): 80,
    ("ladder", 5, "Easy"): 200,
    ("ladder", 5, "Hard"): 200,
    ("ladder", 7, "Easy"): 200,
    ("ladder", 7, "Hard"): 200,
    ("ladder", 9, "Easy"): 150,
    ("ladder", 9, "Hard"): 150,
    ("five", 4, "Easy"): 200,
    ("five", 4, "Hard"): 200,
    ("five", 5, "Easy"): 200,
    ("five", 5, "Hard"): 200,
    ("five", 6, "Easy"): 200,
    ("five", 6, "Hard"): 200,
    ("link", 3, "Easy"): 200,
    ("link", 3, "Hard"): 200,
    ("link", 4, "Easy"): 200,
    ("link", 4, "Hard"): 200,
    ("link", 5, "Easy"): 200,
    ("link", 5, "Hard"): 200,
}

QUICK_SEEDS: dict[tuple[str, int, str], int] = {
    ("binary", 10, "Hard"): 2,
    ("sudoku", 9, "Easy"): 2,
    ("sudoku", 9, "Hard"): 1,
    ("crowns", 7, "Hard"): 2,
    ("crowns", 8, "Easy"): 2,
    ("crowns", 8, "Hard"): 1,
    ("patches", 8, "Hard"): 2,
    ("circuit", 7, "Hard"): 2,
    ("circuit", 8, "Easy"): 2,
    ("circuit", 8, "Hard"): 2,
    ("fusion", 5, "Easy"): 2,
    ("fusion", 5, "Hard"): 2,
}


# ---------------------------------------------------------------------------
# Independent data loaders
# ---------------------------------------------------------------------------


@lru_cache
def load_trails_answers(length: int) -> frozenset[str]:
    if length == 5:
        words = (DATA_DIR / "answers.txt").read_text().upper().split()
        return frozenset(words)
    words = (DATA_DIR / "extra_answers.txt").read_text().upper().split()
    return frozenset(w for w in words if len(w) == length)


@lru_cache
def load_wordle_lists(length: int) -> tuple[frozenset[str], frozenset[str]]:
    mystery = frozenset(
        (DATA_DIR / f"wordle-{length}-mystery.txt").read_text().upper().split()
    )
    guess = frozenset(
        (DATA_DIR / f"wordle-{length}-guess.txt").read_text().upper().split()
    )
    return mystery, guess


@lru_cache
def load_ladder_clues() -> dict[str, str]:
    clues: dict[str, str] = {}
    for line in (DATA_DIR / "clues.txt").read_text().upper().splitlines():
        word, clue = line.split(":", 1)
        clues[word] = clue
    return clues


@lru_cache
def load_categories() -> list[tuple[tuple[str, ...], frozenset[str]]]:
    entries = []
    for line in (DATA_DIR / "categories.txt").read_text().strip().splitlines():
        raw_names, raw_examples = line.split(":")
        names = tuple(raw_names.upper().split("|"))
        examples = frozenset(raw_examples.split(","))
        entries.append((names, examples))
    return entries


# ---------------------------------------------------------------------------
# Shared local geometry helper (independent of boredom.puzzles)
# ---------------------------------------------------------------------------


def _ortho_neighbors(cell: int, n: int) -> tuple[int, ...]:
    r, c = divmod(cell, n)
    out = []
    if r > 0:
        out.append((r - 1) * n + c)
    if r + 1 < n:
        out.append((r + 1) * n + c)
    if c > 0:
        out.append(r * n + c - 1)
    if c + 1 < n:
        out.append(r * n + c + 1)
    return tuple(out)


def _path_turns(path: list[int] | tuple[int, ...]) -> int:
    if len(path) < 3:
        return 0
    count = 0
    for i in range(len(path) - 2):
        if path[i + 1] - path[i] != path[i + 2] - path[i + 1]:
            count += 1
    return count


# ---------------------------------------------------------------------------
# 1. Binary (Binairo+)
# ---------------------------------------------------------------------------


def verify_binary_solution(
    board: list[int] | tuple[int, ...],
    links: dict[tuple[int, int], bool],
    solution: list[int] | tuple[int, ...],
    n: int,
) -> tuple[bool, str]:
    if len(board) != n * n or len(solution) != n * n:
        return False, "wrong board length"
    half = n // 2
    for i, (clue, val) in enumerate(zip(board, solution)):
        if val not in (1, 2):
            return False, f"invalid value {val} at cell {i}"
        if clue not in (0, 1, 2):
            return False, f"invalid clue {clue} at cell {i}"
        if clue and val != clue:
            return False, f"clue mismatch at cell {i}"
    # Row constraints
    for r in range(n):
        row = solution[r * n : (r + 1) * n]
        if row.count(1) != half or row.count(2) != half:
            return False, f"row {r} unbalanced"
        for c in range(n - 2):
            if row[c] == row[c + 1] == row[c + 2]:
                return False, f"row {r} triple at col {c}"
    # Column constraints
    for c in range(n):
        col = [solution[r * n + c] for r in range(n)]
        if col.count(1) != half or col.count(2) != half:
            return False, f"col {c} unbalanced"
        for r in range(n - 2):
            if col[r] == col[r + 1] == col[r + 2]:
                return False, f"col {c} triple at row {r}"
    # Link constraints
    for (a, b), eq in links.items():
        if not (0 <= a < n * n and 0 <= b < n * n):
            return False, f"link out of range ({a}, {b})"
        ra, ca = divmod(a, n)
        rb, cb = divmod(b, n)
        if abs(ra - rb) + abs(ca - cb) != 1:
            return False, f"non-adjacent link ({a}, {b})"
        if (solution[a] == solution[b]) != eq:
            return False, f"link violated at ({a}, {b})"
    return True, ""


def _binary_propagate(
    grid: list[int],
    n: int,
    adj_links: list[list[tuple[int, bool]]],
) -> bool:
    """Cell-level propagation: links, no-triples, and row/col balance quotas."""
    half = n // 2
    changed = True
    while changed:
        changed = False
        # 1. Link propagation
        for i in range(n * n):
            vi = grid[i]
            if not vi:
                continue
            for j, eq in adj_links[i]:
                need = vi if eq else (3 - vi)
                vj = grid[j]
                if vj == 0:
                    grid[j] = need
                    changed = True
                elif vj != need:
                    return False
        # 2. Row and column checks (triples + balance)
        for is_col in (False, True):
            for line_idx in range(n):
                c1 = 0
                c2 = 0
                for k in range(n):
                    idx = k * n + line_idx if is_col else line_idx * n + k
                    v = grid[idx]
                    if v == 1:
                        c1 += 1
                    elif v == 2:
                        c2 += 1
                if c1 > half or c2 > half:
                    return False
                if c1 == half and c1 + c2 < n:
                    for k in range(n):
                        idx = k * n + line_idx if is_col else line_idx * n + k
                        if grid[idx] == 0:
                            grid[idx] = 2
                            changed = True
                elif c2 == half and c1 + c2 < n:
                    for k in range(n):
                        idx = k * n + line_idx if is_col else line_idx * n + k
                        if grid[idx] == 0:
                            grid[idx] = 1
                            changed = True
                # Sliding window of 3 for triples
                for k in range(n - 2):
                    i0 = k * n + line_idx if is_col else line_idx * n + k
                    i1 = (k + 1) * n + line_idx if is_col else line_idx * n + (k + 1)
                    i2 = (k + 2) * n + line_idx if is_col else line_idx * n + (k + 2)
                    v0, v1, v2 = grid[i0], grid[i1], grid[i2]
                    if v0 and v0 == v1 == v2:
                        return False
                    if v0 == 0 and v1 and v1 == v2:
                        grid[i0] = 3 - v1
                        changed = True
                    elif v1 == 0 and v0 and v0 == v2:
                        grid[i1] = 3 - v0
                        changed = True
                    elif v2 == 0 and v0 and v0 == v1:
                        grid[i2] = 3 - v0
                        changed = True
    return True


def solve_binary(
    board: list[int] | tuple[int, ...],
    links: dict[tuple[int, int], bool],
    n: int,
    limit: int = 2,
) -> tuple[list[tuple[int, ...]], int]:
    """Independent constraint-propagation + backtracking solver for Binairo+.

    Uses cell-level propagation (links, triples, balance) plus independent
    1D recursive line-feasibility propagation when local rules stall, then
    branches on the most constrained cell to count solutions up to ``limit``.
    """
    adj_links: list[list[tuple[int, bool]]] = [[] for _ in range(n * n)]
    row_links: list[dict[int, bool]] = [{} for _ in range(n)]
    col_links: list[dict[int, bool]] = [{} for _ in range(n)]
    for (a, b), eq in links.items():
        adj_links[a].append((b, eq))
        adj_links[b].append((a, eq))
        lo, hi = (a, b) if a < b else (b, a)
        ra, ca = divmod(lo, n)
        rb, cb = divmod(hi, n)
        if ra == rb and cb == ca + 1:
            row_links[ra][ca] = eq
        elif ca == cb and rb == ra + 1:
            col_links[ca][ra] = eq

    solutions: list[tuple[int, ...]] = []
    nodes = 0

    def propagate_full(state: list[int]) -> bool:
        while True:
            if not _binary_propagate(state, n, adj_links):
                return False
            if 0 not in state:
                return True
            progressed = False
            for r in range(n):
                line = [state[r * n + c] for c in range(n)]
                if 0 not in line:
                    continue
                ok, forced = _line_forced_values(line, row_links[r])
                if not ok:
                    return False
                for c, v in forced.items():
                    state[r * n + c] = v
                    progressed = True
            for c in range(n):
                line = [state[r * n + c] for r in range(n)]
                if 0 not in line:
                    continue
                ok, forced = _line_forced_values(line, col_links[c])
                if not ok:
                    return False
                for r, v in forced.items():
                    state[r * n + c] = v
                    progressed = True
            if not progressed:
                return True

    def dfs(state: list[int]) -> None:
        nonlocal nodes
        if len(solutions) >= limit:
            return
        nodes += 1
        if not propagate_full(state):
            return
        # Pick unassigned cell with strongest local constraints
        best_cell = -1
        best_score = -1
        row_filled = [0] * n
        col_filled = [0] * n
        for idx, v in enumerate(state):
            if v:
                r, c = divmod(idx, n)
                row_filled[r] += 1
                col_filled[c] += 1
        for idx, v in enumerate(state):
            if v == 0:
                r, c = divmod(idx, n)
                score = len(adj_links[idx]) * 4 + row_filled[r] + col_filled[c]
                if score > best_score:
                    best_score = score
                    best_cell = idx
        if best_cell < 0:
            sol = tuple(state)
            ok, _ = verify_binary_solution(board, links, sol, n)
            if ok:
                solutions.append(sol)
            return
        for val in (1, 2):
            nxt = state[:]
            nxt[best_cell] = val
            dfs(nxt)
            if len(solutions) >= limit:
                return

    dfs(list(board))
    return solutions, nodes


def _line_forced_values(
    vals: list[int], line_links: dict[int, bool]
) -> tuple[bool, dict[int, int]]:
    """Independently enumerate valid completions of one 1D Binairo+ line.

    Returns ``(feasible, {pos: forced_val})`` using pure 1D recursive search
    without global pattern tables.
    """
    n = len(vals)
    half = n // 2
    seen_bits = [0] * n
    found_any = False
    buf = vals[:]

    def rec(pos: int, c1: int, c2: int) -> None:
        nonlocal found_any
        if pos == n:
            found_any = True
            for idx, v in enumerate(buf):
                seen_bits[idx] |= v  # 1 -> bit 0, 2 -> bit 1
            return
        rem = n - pos
        fixed = vals[pos]
        candidates = (fixed,) if fixed else (1, 2)
        for v in candidates:
            nc1 = c1 + (1 if v == 1 else 0)
            nc2 = c2 + (1 if v == 2 else 0)
            if nc1 > half or nc2 > half:
                continue
            if nc1 + rem - 1 < half or nc2 + rem - 1 < half:
                continue
            if pos >= 2 and buf[pos - 1] == v and buf[pos - 2] == v:
                continue
            if pos - 1 in line_links:
                eq = line_links[pos - 1]
                if (buf[pos - 1] == v) != eq:
                    continue
            buf[pos] = v
            rec(pos + 1, nc1, nc2)
        buf[pos] = fixed

    rec(0, 0, 0)
    if not found_any:
        return False, {}
    forced = {}
    for idx, bits in enumerate(seen_bits):
        if vals[idx] == 0:
            if bits == 1:
                forced[idx] = 1
            elif bits == 2:
                forced[idx] = 2
    return True, forced


def check_binary_human_solvable(
    board: list[int] | tuple[int, ...],
    links: dict[tuple[int, int], bool],
    n: int,
) -> tuple[bool, int, tuple[int, ...] | None]:
    """Verify whether Binairo+ is solvable via single-line deductions without guessing."""
    row_links: list[dict[int, bool]] = [{} for _ in range(n)]
    col_links: list[dict[int, bool]] = [{} for _ in range(n)]
    for (a, b), eq in links.items():
        if a > b:
            a, b = b, a
        ra, ca = divmod(a, n)
        rb, cb = divmod(b, n)
        if ra == rb and cb == ca + 1:
            row_links[ra][ca] = eq
        elif ca == cb and rb == ra + 1:
            col_links[ca][ra] = eq

    work = list(board)
    rounds = 0
    while 0 in work:
        step_moves: dict[int, int] = {}
        for r in range(n):
            line = [work[r * n + c] for c in range(n)]
            if 0 not in line:
                continue
            ok, forced = _line_forced_values(line, row_links[r])
            if not ok:
                return False, rounds, None
            for c, v in forced.items():
                cell = r * n + c
                if cell in step_moves and step_moves[cell] != v:
                    return False, rounds, None
                step_moves[cell] = v
        for c in range(n):
            line = [work[r * n + c] for r in range(n)]
            if 0 not in line:
                continue
            ok, forced = _line_forced_values(line, col_links[c])
            if not ok:
                return False, rounds, None
            for r, v in forced.items():
                cell = r * n + c
                if cell in step_moves and step_moves[cell] != v:
                    return False, rounds, None
                step_moves[cell] = v
        if not step_moves:
            return False, rounds, None
        rounds += 1
        for cell, v in step_moves.items():
            work[cell] = v
    return True, rounds, tuple(work)


# ---------------------------------------------------------------------------
# 2. Sudoku (Mini Sudoku) - Algorithm X / Dancing Links (DLX)
# ---------------------------------------------------------------------------


def verify_sudoku_solution(
    board: list[int] | tuple[int, ...],
    solution: list[int] | tuple[int, ...],
    n: int,
) -> tuple[bool, str]:
    if len(board) != n * n or len(solution) != n * n:
        return False, "wrong board length"
    expected = set(range(1, n + 1))
    for i, (clue, val) in enumerate(zip(board, solution)):
        if val not in expected:
            return False, f"invalid digit {val} at cell {i}"
        if clue and val != clue:
            return False, f"clue mismatch at cell {i}"
    for r in range(n):
        if set(solution[r * n : (r + 1) * n]) != expected:
            return False, f"row {r} invalid"
    for c in range(n):
        if {solution[r * n + c] for r in range(n)} != expected:
            return False, f"col {c} invalid"
    h = math.isqrt(n)
    w = n // h
    for br in range(0, n, h):
        for bc in range(0, n, w):
            box = {
                solution[r * n + c]
                for r in range(br, br + h)
                for c in range(bc, bc + w)
            }
            if box != expected:
                return False, f"box ({br},{bc}) invalid"
    return True, ""


def solve_sudoku_dlx(
    board: list[int] | tuple[int, ...], n: int, limit: int = 2
) -> tuple[list[tuple[int, ...]], int]:
    """Independent Algorithm X / Dancing Links (DLX) exact-cover Sudoku solver."""
    h = math.isqrt(n)
    w = n // h
    boxes_across = n // w
    n2 = n * n
    num_cols = 4 * n2

    # Node 0 is root; nodes 1..num_cols are column headers.
    L = list(range(num_cols + 1))
    R = list(range(num_cols + 1))
    U = list(range(num_cols + 1))
    D = list(range(num_cols + 1))
    C = list(range(num_cols + 1))
    S = [0] * (num_cols + 1)
    row_meta: list[tuple[int, int]] = [(-1, -1)] * (num_cols + 1)

    for c in range(num_cols + 1):
        L[c] = (c - 1) % (num_cols + 1)
        R[c] = (c + 1) % (num_cols + 1)

    def add_row(cell: int, digit: int, cols: tuple[int, int, int, int]) -> None:
        first = -1
        prev = -1
        for col in cols:
            node = len(L)
            L.append(node)
            R.append(node)
            U.append(U[col])
            D.append(col)
            C.append(col)
            row_meta.append((cell, digit))
            D[U[col]] = node
            U[col] = node
            S[col] += 1
            if first == -1:
                first = node
            else:
                L[node] = prev
                R[prev] = node
            prev = node
        L[first] = prev
        R[prev] = first

    # Validate fixed clues don't conflict and restrict rows for fixed cells.
    used_rows = [set() for _ in range(n)]
    used_cols = [set() for _ in range(n)]
    used_boxes = [set() for _ in range(n)]
    for cell, val in enumerate(board):
        if val:
            if not (1 <= val <= n):
                return [], 0
            r, c = divmod(cell, n)
            b = (r // h) * boxes_across + (c // w)
            if val in used_rows[r] or val in used_cols[c] or val in used_boxes[b]:
                return [], 0
            used_rows[r].add(val)
            used_cols[c].add(val)
            used_boxes[b].add(val)

    for cell in range(n2):
        r, c = divmod(cell, n)
        b = (r // h) * boxes_across + (c // w)
        fixed = board[cell]
        digits = (fixed,) if fixed else range(1, n + 1)
        for d in digits:
            if not fixed and (
                d in used_rows[r] or d in used_cols[c] or d in used_boxes[b]
            ):
                continue
            col_cell = 1 + cell
            col_row = 1 + n2 + r * n + (d - 1)
            col_col = 1 + 2 * n2 + c * n + (d - 1)
            col_box = 1 + 3 * n2 + b * n + (d - 1)
            add_row(cell, d, (col_cell, col_row, col_col, col_box))

    def cover(col: int) -> None:
        R[L[col]] = R[col]
        L[R[col]] = L[col]
        i = D[col]
        while i != col:
            j = R[i]
            while j != i:
                U[D[j]] = U[j]
                D[U[j]] = D[j]
                S[C[j]] -= 1
                j = R[j]
            i = D[i]

    def uncover(col: int) -> None:
        i = U[col]
        while i != col:
            j = L[i]
            while j != i:
                S[C[j]] += 1
                U[D[j]] = j
                D[U[j]] = j
                j = L[j]
            i = U[i]
        R[L[col]] = col
        L[R[col]] = col

    solutions: list[tuple[int, ...]] = []
    chosen: list[int] = []
    nodes = 0

    def search() -> None:
        nonlocal nodes
        if len(solutions) >= limit:
            return
        nodes += 1
        if R[0] == 0:
            sol = [0] * n2
            for node in chosen:
                cell, digit = row_meta[node]
                sol[cell] = digit
            solutions.append(tuple(sol))
            return
        # S-heuristic: choose column with fewest 1s
        best_col = R[0]
        best_size = S[best_col]
        c = R[best_col]
        while c != 0:
            if S[c] < best_size:
                best_size = S[c]
                best_col = c
                if best_size <= 1:
                    break
            c = R[c]
        if best_size == 0:
            return
        cover(best_col)
        r = D[best_col]
        while r != best_col:
            chosen.append(r)
            j = R[r]
            while j != r:
                cover(C[j])
                j = R[j]
            search()
            chosen.pop()
            j = L[r]
            while j != r:
                uncover(C[j])
                j = L[j]
            if len(solutions) >= limit:
                break
            r = D[r]
        uncover(best_col)

    search()
    return solutions, nodes


def _sudoku_singles_rounds(board: list[int] | tuple[int, ...], n: int) -> tuple[int, int]:
    """Count naked-single deduction rounds and remaining unsolved cells."""
    h = math.isqrt(n)
    w = n // h
    work = list(board)
    all_digits = (1 << n) - 1
    rounds = 0
    while True:
        row_mask = [0] * n
        col_mask = [0] * n
        box_mask = [0] * n
        boxes_across = n // w
        for idx, v in enumerate(work):
            if v:
                bit = 1 << (v - 1)
                r, c = divmod(idx, n)
                b = (r // h) * boxes_across + (c // w)
                row_mask[r] |= bit
                col_mask[c] |= bit
                box_mask[b] |= bit
        moves = []
        for idx, v in enumerate(work):
            if not v:
                r, c = divmod(idx, n)
                b = (r // h) * boxes_across + (c // w)
                avail = all_digits & ~(row_mask[r] | col_mask[c] | box_mask[b])
                if avail and (avail & (avail - 1)) == 0:
                    moves.append((idx, avail.bit_length()))
        if not moves:
            break
        rounds += 1
        for idx, d in moves:
            work[idx] = d
    return rounds, work.count(0)


# ---------------------------------------------------------------------------
# 3. Crowns
# ---------------------------------------------------------------------------


def check_regions_connected(regions: list[int] | tuple[int, ...], n: int) -> tuple[bool, str]:
    """Independent BFS check that every region 0..n-1 is non-empty and 4-connected."""
    if len(regions) != n * n:
        return False, "wrong regions length"
    cells_by_region: list[list[int]] = [[] for _ in range(n)]
    for idx, reg in enumerate(regions):
        if not (0 <= reg < n):
            return False, f"region id {reg} out of range"
        cells_by_region[reg].append(idx)
    for reg, cells in enumerate(cells_by_region):
        if not cells:
            return False, f"region {reg} is empty"
        cell_set = set(cells)
        visited = {cells[0]}
        q = deque([cells[0]])
        while q:
            cur = q.popleft()
            for nxt in _ortho_neighbors(cur, n):
                if nxt in cell_set and nxt not in visited:
                    visited.add(nxt)
                    q.append(nxt)
        if len(visited) != len(cell_set):
            return False, f"region {reg} is disconnected"
    return True, ""


def verify_crowns_solution(
    regions: list[int] | tuple[int, ...],
    answer: list[int] | tuple[int, ...],
    n: int,
) -> tuple[bool, str]:
    ok, err = check_regions_connected(regions, n)
    if not ok:
        return False, err
    if len(answer) != n:
        return False, f"expected {n} crowns, got {len(answer)}"
    rows_seen = set()
    cols_seen = set()
    regs_seen = set()
    coords = []
    for cell in answer:
        if not (0 <= cell < n * n):
            return False, f"crown cell {cell} out of range"
        r, c = divmod(cell, n)
        reg = regions[cell]
        if r in rows_seen or c in cols_seen or reg in regs_seen:
            return False, f"duplicate row/col/region at cell {cell}"
        for pr, pc in coords:
            if max(abs(r - pr), abs(c - pc)) <= 1:
                return False, f"touching crowns at ({r},{c}) and ({pr},{pc})"
        rows_seen.add(r)
        cols_seen.add(c)
        regs_seen.add(reg)
        coords.append((r, c))
    return True, ""


def solve_crowns(
    regions: list[int] | tuple[int, ...], n: int, limit: int = 2
) -> tuple[list[tuple[int, ...]], int]:
    """Independent MRV backtracking solver for Crowns (does not use rosters)."""
    reg_cells: list[list[tuple[int, int, int]]] = [[] for _ in range(n)]
    for idx, reg in enumerate(regions):
        r, c = divmod(idx, n)
        reg_cells[reg].append((idx, r, c))

    solutions: list[tuple[int, ...]] = []
    placed: list[tuple[int, int, int]] = []  # (cell, r, c)
    nodes = 0

    def dfs(used_rows: int, used_cols: int, used_regs: int) -> None:
        nonlocal nodes
        if len(solutions) >= limit:
            return
        nodes += 1
        if used_regs == (1 << n) - 1:
            # Canonical order: sorted by row (matching boredom's tuple order)
            sol = tuple(cell for cell, _, _ in sorted(placed, key=lambda x: x[1]))
            solutions.append(sol)
            return

        # MRV across unassigned regions
        best_reg = -1
        best_opts: list[tuple[int, int, int]] | None = None
        for reg in range(n):
            if used_regs & (1 << reg):
                continue
            opts = []
            for idx, r, c in reg_cells[reg]:
                if (used_rows & (1 << r)) or (used_cols & (1 << c)):
                    continue
                touching = False
                for _, pr, pc in placed:
                    if abs(r - pr) <= 1 and abs(c - pc) <= 1:
                        touching = True
                        break
                if not touching:
                    opts.append((idx, r, c))
            if not opts:
                return
            if best_opts is None or len(opts) < len(best_opts):
                best_reg = reg
                best_opts = opts
                if len(best_opts) == 1:
                    break

        assert best_opts is not None
        next_regs = used_regs | (1 << best_reg)
        for idx, r, c in best_opts:
            placed.append((idx, r, c))
            dfs(used_rows | (1 << r), used_cols | (1 << c), next_regs)
            placed.pop()
            if len(solutions) >= limit:
                return

    dfs(0, 0, 0)
    return solutions, nodes


def _crowns_forced_singles(regions: list[int] | tuple[int, ...], n: int) -> tuple[int, int]:
    """Count how many crowns are forced purely by single-spot row/col/region deductions."""
    available = set(range(n * n))
    placed = 0
    while placed < n and available:
        forced_cell = None
        # Check rows, cols, regions for size-1 candidate sets
        for unit_fn in (
            lambda i: i // n,
            lambda i: i % n,
            lambda i: regions[i],
        ):
            buckets: dict[int, list[int]] = {}
            for cell in available:
                buckets.setdefault(unit_fn(cell), []).append(cell)
            for cells in buckets.values():
                if len(cells) == 1:
                    forced_cell = cells[0]
                    break
            if forced_cell is not None:
                break
        if forced_cell is None:
            break
        placed += 1
        fr, fc = divmod(forced_cell, n)
        freg = regions[forced_cell]
        available = {
            cell
            for cell in available
            if cell // n != fr
            and cell % n != fc
            and regions[cell] != freg
            and max(abs(cell // n - fr), abs(cell % n - fc)) > 1
        }
    return placed, len(available)


# ---------------------------------------------------------------------------
# 4. Patches (Patchwork)
# ---------------------------------------------------------------------------


def _rect_geometry(cells: frozenset[int] | set[int], n: int) -> tuple[bool, int, int]:
    if not cells:
        return False, 0, 0
    rows = [c // n for c in cells]
    cols = [c % n for c in cells]
    r0, r1 = min(rows), max(rows)
    c0, c1 = min(cols), max(cols)
    h = r1 - r0 + 1
    w = c1 - c0 + 1
    if len(cells) != h * w:
        return False, 0, 0
    for r in range(r0, r1 + 1):
        for c in range(c0, c1 + 1):
            if r * n + c not in cells:
                return False, 0, 0
    return True, w, h


def _shape_code(w: int, h: int) -> str:
    if w == h:
        return "="
    return ">" if w > h else "^"


def verify_patches_solution(
    labels: dict[int, tuple[int | None, str]],
    pieces: list[frozenset[int]] | tuple[frozenset[int], ...],
    n: int,
) -> tuple[bool, str]:
    covered: set[int] = set()
    clues_covered: set[int] = set()
    for piece in pieces:
        ok, w, h = _rect_geometry(piece, n)
        if not ok:
            return False, f"non-rectangular piece {sorted(piece)}"
        if covered & piece:
            return False, "overlapping pieces"
        covered.update(piece)
        in_piece = [c for c in piece if c in labels]
        if len(in_piece) != 1:
            return False, f"piece has {len(in_piece)} clues"
        clue_cell = in_piece[0]
        clues_covered.add(clue_cell)
        area, mark = labels[clue_cell]
        if area is not None and len(piece) != area:
            return False, f"area mismatch at {clue_cell}: {len(piece)} != {area}"
        if mark and _shape_code(w, h) != mark:
            return False, f"shape mismatch at {clue_cell}"
    if covered != set(range(n * n)):
        return False, "grid not fully covered"
    if clues_covered != set(labels.keys()):
        return False, "not all clues covered"
    return True, ""


def solve_patches(
    labels: dict[int, tuple[int | None, str]],
    n: int,
    limit: int = 2,
) -> tuple[list[tuple[frozenset[int], ...]], int, float]:
    """Independent bitmask exact-cover backtracking solver for Patchwork."""
    n2 = n * n
    all_cells_mask = (1 << n2) - 1
    clue_cells = sorted(labels.keys())
    all_clues_mask = 0
    for c in clue_cells:
        all_clues_mask |= 1 << c

    # Precompute valid rectangle bitmasks for every clue
    clue_rects: list[list[int]] = []
    # Also map each cell -> list of (clue_idx, rect_mask) that can cover it
    cell_coverers: list[list[tuple[int, int]]] = [[] for _ in range(n2)]

    for ci, pos in enumerate(clue_cells):
        area, mark = labels[pos]
        pr, pc = divmod(pos, n)
        pos_bit = 1 << pos
        rects: list[int] = []
        areas = (area,) if area is not None else range(1, n2 + 1)
        for a in areas:
            for w in range(1, min(n, a) + 1):
                if a % w != 0:
                    continue
                h = a // w
                if h > n:
                    continue
                if mark and _shape_code(w, h) != mark:
                    continue
                r_start = max(0, pr - h + 1)
                r_end = min(pr, n - h)
                c_start = max(0, pc - w + 1)
                c_end = min(pc, n - w)
                row_bits = (1 << w) - 1
                for r0 in range(r_start, r_end + 1):
                    for c0 in range(c_start, c_end + 1):
                        mask = 0
                        for r in range(r0, r0 + h):
                            mask |= row_bits << (r * n + c0)
                        if (mask & all_clues_mask) == pos_bit:
                            rects.append(mask)
        clue_rects.append(rects)
        for mask in rects:
            m = mask
            while m:
                lsb = m & -m
                cell = lsb.bit_length() - 1
                cell_coverers[cell].append((ci, mask))
                m ^= lsb

    avg_options = (
        sum(len(r) for r in clue_rects) / len(clue_rects) if clue_rects else 0.0
    )

    solutions: list[tuple[frozenset[int], ...]] = []
    chosen_masks: list[int] = []
    nodes = 0

    def mask_to_frozenset(mask: int) -> frozenset[int]:
        out = []
        m = mask
        while m:
            lsb = m & -m
            out.append(lsb.bit_length() - 1)
            m ^= lsb
        return frozenset(out)

    def dfs(occupied: int, used_clues: int) -> None:
        nonlocal nodes
        if len(solutions) >= limit:
            return
        nodes += 1
        if occupied == all_cells_mask:
            solutions.append(tuple(mask_to_frozenset(m) for m in chosen_masks))
            return

        # Choose the uncovered cell with the minimum number of legal covering rectangles
        best_opts: list[tuple[int, int]] | None = None
        uncovered = all_cells_mask ^ occupied
        u = uncovered
        while u:
            lsb = u & -u
            cell = lsb.bit_length() - 1
            opts = [
                (ci, mask)
                for ci, mask in cell_coverers[cell]
                if not (used_clues & (1 << ci)) and not (mask & occupied)
            ]
            if not opts:
                return
            if best_opts is None or len(opts) < len(best_opts):
                best_opts = opts
                if len(best_opts) == 1:
                    break
            u ^= lsb

        assert best_opts is not None
        for ci, mask in best_opts:
            chosen_masks.append(mask)
            dfs(occupied | mask, used_clues | (1 << ci))
            chosen_masks.pop()
            if len(solutions) >= limit:
                return

    dfs(0, 0)
    return solutions, nodes, avg_options


# ---------------------------------------------------------------------------
# 5. Circuit (Zip)
# ---------------------------------------------------------------------------


def verify_circuit_solution(
    path: list[int] | tuple[int, ...],
    labels: dict[int, int],
    walls: set[tuple[int, int]],
    n: int,
) -> tuple[bool, str]:
    n2 = n * n
    if len(path) != n2:
        return False, f"path length {len(path)} != {n2}"
    if len(set(path)) != n2 or min(path) < 0 or max(path) >= n2:
        return False, "path does not visit every cell once"
    norm_walls = set()
    for a, b in walls:
        if not (0 <= a < n2 and 0 <= b < n2):
            return False, f"wall out of bounds ({a}, {b})"
        ra, ca = divmod(a, n)
        rb, cb = divmod(b, n)
        if abs(ra - rb) + abs(ca - cb) != 1:
            return False, f"non-adjacent wall ({a}, {b})"
        norm_walls.add((min(a, b), max(a, b)))
    for i in range(n2 - 1):
        a, b = path[i], path[i + 1]
        ra, ca = divmod(a, n)
        rb, cb = divmod(b, n)
        if abs(ra - rb) + abs(ca - cb) != 1:
            return False, f"non-adjacent step {a} -> {b}"
        if (min(a, b), max(a, b)) in norm_walls:
            return False, f"wall crossed at ({a}, {b})"
    num_cp = len(labels)
    if set(labels.values()) != set(range(1, num_cp + 1)):
        return False, "checkpoint numbers not 1..K"
    if labels.get(path[0]) != 1:
        return False, "path does not start at checkpoint 1"
    if labels.get(path[-1]) != num_cp:
        return False, "path does not end at final checkpoint"
    seen_cp = 0
    for cell in path:
        if cell in labels:
            seen_cp += 1
            if labels[cell] != seen_cp:
                return False, f"checkpoint out of order at {cell}"
    return True, ""


def count_circuit_paths(
    labels: dict[int, int],
    walls: set[tuple[int, int]],
    n: int,
    solution_cap: int = 16,
    node_limit: int = 40_000,
) -> dict[str, int | bool | float]:
    """Independent bounded Hamiltonian path counter for Circuit (Zip)."""
    n2 = n * n
    norm_walls = set()
    for a, b in walls:
        if not (0 <= a < n2 and 0 <= b < n2):
            return False, f"wall out of bounds ({a}, {b})"
        ra, ca = divmod(a, n)
        rb, cb = divmod(b, n)
        if abs(ra - rb) + abs(ca - cb) != 1:
            return False, f"non-adjacent wall ({a}, {b})"
        norm_walls.add((min(a, b), max(a, b)))
    adj: list[tuple[int, ...]] = [
        tuple(
            j
            for j in _ortho_neighbors(i, n)
            if (min(i, j), max(i, j)) not in norm_walls
        )
        for i in range(n2)
    ]
    adj_mask = [0] * n2
    for i in range(n2):
        m = 0
        for j in adj[i]:
            m |= 1 << j
        adj_mask[i] = m

    num_cp = len(labels)
    start = next(c for c, v in labels.items() if v == 1)
    end = next(c for c, v in labels.items() if v == num_cp)
    all_mask = (1 << n2) - 1

    count = 0
    nodes = 0
    branch_sum = 0
    branch_nodes = 0
    capped_nodes = False

    def is_connected(curr: int, unvisited: int) -> bool:
        # Bitmask flood-fill starting from curr through unvisited cells
        reach = 1 << curr
        frontier = reach
        while frontier:
            nxt = 0
            f = frontier
            while f:
                lsb = f & -f
                cell = lsb.bit_length() - 1
                nxt |= adj_mask[cell]
                f ^= lsb
            nxt &= unvisited & ~reach
            reach |= nxt
            frontier = nxt
        return (reach & unvisited) == unvisited

    def dfs(curr: int, visited: int, depth: int, need_cp: int) -> None:
        nonlocal count, nodes, branch_sum, branch_nodes, capped_nodes
        if count >= solution_cap or capped_nodes:
            return
        nodes += 1
        if nodes > node_limit:
            capped_nodes = True
            return
        if depth == n2:
            if curr == end and need_cp == num_cp + 1:
                count += 1
            return

        unvisited = all_mask ^ visited
        # Connectivity check prevents wasting time in split graphs
        if not is_connected(curr, unvisited):
            return

        # Forced-move / dead-end degree analysis on unvisited cells != end
        forced_target = -1
        u = unvisited & ~(1 << end)
        while u:
            lsb = u & -u
            cell = lsb.bit_length() - 1
            deg_unvis = (adj_mask[cell] & unvisited).bit_count()
            adj_curr = bool(adj_mask[cell] & (1 << curr))
            total_deg = deg_unvis + (1 if adj_curr else 0)
            if total_deg <= 1:
                if not adj_curr:
                    return
                if forced_target != -1:
                    return
                forced_target = cell
            u ^= lsb

        # Candidate moves from curr
        cand_mask = adj_mask[curr] & unvisited
        if forced_target != -1:
            cand_mask &= 1 << forced_target

        cands = []
        m = cand_mask
        while m:
            lsb = m & -m
            nxt = lsb.bit_length() - 1
            m ^= lsb
            cp = labels.get(nxt)
            if cp is not None and cp != need_cp:
                continue
            if nxt == end and depth != n2 - 1:
                continue
            deg = (adj_mask[nxt] & unvisited).bit_count()
            cands.append((deg, nxt))

        if not cands:
            return
        cands.sort()
        branch_sum += len(cands)
        branch_nodes += 1

        for _, nxt in cands:
            nxt_cp = need_cp + (1 if nxt in labels else 0)
            dfs(nxt, visited | (1 << nxt), depth + 1, nxt_cp)
            if count >= solution_cap or capped_nodes:
                return

    dfs(start, 1 << start, 1, 2)
    return {
        "solutions": count,
        "capped_solutions": count >= solution_cap,
        "capped_nodes": capped_nodes,
        "nodes": nodes,
        "avg_branching": branch_sum / branch_nodes if branch_nodes else 0.0,
    }


# ---------------------------------------------------------------------------
# 6. Fusion (Sumbreak)
# ---------------------------------------------------------------------------


def merge_ref(a: int, b: int) -> int | None:
    """Independent merge algebra reference for Fusion."""
    if a == 0 or b == 0:
        return None
    if a < 0 and b < 0:
        return None
    if a > 0 and b > 0:
        return 2 * a if a == b else None
    op, val = (a, b) if a < 0 else (b, a)
    if op == -1:
        return val * 2
    if op == -2:
        return val * 4
    if op == -3:
        return val + 2
    return None


def verify_fusion_solution(
    board: list[int] | tuple[int, ...],
    moves: list[tuple[int, int]] | tuple[tuple[int, int], ...],
    n: int,
) -> tuple[bool, str]:
    if len(board) != n * n:
        return False, "wrong board length"
    work = list(board)
    for step, (src, dst) in enumerate(moves):
        if not (0 <= src < n * n and 0 <= dst < n * n):
            return False, f"step {step}: index out of range"
        rs, cs = divmod(src, n)
        rd, cd = divmod(dst, n)
        if abs(rs - rd) + abs(cs - cd) != 1:
            return False, f"step {step}: non-adjacent ({src}, {dst})"
        res = merge_ref(work[src], work[dst])
        if res is None:
            return False, f"step {step}: illegal merge ({work[src]}, {work[dst]})"
        work[dst] = res
        work[src] = 0
    nonzero = [v for v in work if v != 0]
    if len(nonzero) != 1 or nonzero[0] <= 0:
        return False, f"final board invalid: {nonzero}"
    return True, ""


def solve_fusion_dfs(
    board: list[int] | tuple[int, ...],
    n: int,
    node_limit: int = 20_000,
) -> dict[str, int | bool | float]:
    """Independent bounded forward DFS solver for Fusion."""
    adj = [_ortho_neighbors(i, n) for i in range(n * n)]
    seen: set[tuple[int, ...]] = set()
    nodes = 0
    dead_ends = 0
    branch_sum = 0
    branch_nodes = 0
    hit_limit = False

    def is_connected(state: tuple[int, ...]) -> bool:
        live = [i for i, v in enumerate(state) if v != 0]
        if len(live) <= 1:
            return True
        live_set = set(live)
        visited = {live[0]}
        stack = [live[0]]
        while stack:
            cur = stack.pop()
            for nxt in adj[cur]:
                if nxt in live_set and nxt not in visited:
                    visited.add(nxt)
                    stack.append(nxt)
        return len(visited) == len(live_set)

    def dfs(state: tuple[int, ...]) -> bool:
        nonlocal nodes, dead_ends, branch_sum, branch_nodes, hit_limit
        if hit_limit:
            return False
        if state in seen:
            return False
        nodes += 1
        if nodes > node_limit:
            hit_limit = True
            return False
        seen.add(state)

        live_idx = [i for i, v in enumerate(state) if v != 0]
        if len(live_idx) == 1:
            return state[live_idx[0]] > 0

        if not is_connected(state):
            dead_ends += 1
            return False

        # When no operators remain, total sum is conserved and must be a power of 2
        # times the gcd of remaining tiles.
        if all(state[i] > 0 for i in live_idx):
            vals = [state[i] for i in live_idx]
            g = math.gcd(*vals)
            total = sum(vals) // g
            if total & (total - 1):
                dead_ends += 1
                return False

        moves = []
        for i in live_idx:
            vi = state[i]
            for j in adj[i]:
                vj = state[j]
                if vj != 0:
                    res = merge_ref(vi, vj)
                    if res is not None:
                        moves.append((i, j, res))
        if not moves:
            dead_ends += 1
            return False

        # Prefer merging smaller tiles first (heuristic independent of generator)
        moves.sort(key=lambda m: (m[2], m[0], m[1]))
        branch_sum += len(moves)
        branch_nodes += 1
        for src, dst, res in moves:
            nxt = list(state)
            nxt[dst] = res
            nxt[src] = 0
            if dfs(tuple(nxt)):
                return True
            if hit_limit:
                return False
        dead_ends += 1
        return False

    solved = dfs(tuple(board))
    return {
        "solved": solved,
        "hit_limit": hit_limit,
        "nodes": nodes,
        "dead_ends": dead_ends,
        "dead_end_rate": dead_ends / nodes if nodes else 0.0,
        "avg_branching": branch_sum / branch_nodes if branch_nodes else 0.0,
    }


# ---------------------------------------------------------------------------
# 7. Trails (Word Trails)
# ---------------------------------------------------------------------------


def verify_trails_solution(
    board: list[str] | tuple[str, ...],
    words: list[str] | tuple[str, ...],
    solution: list[list[int]] | tuple[tuple[int, ...], ...],
    n: int,
) -> tuple[bool, str]:
    n2 = n * n
    if len(board) != n2 or len(words) != n or len(solution) != n:
        return False, "dimension mismatch"
    if len(set(words)) != n:
        return False, "duplicate words"
    valid_words = load_trails_answers(n)
    for w in words:
        if len(w) != n or w not in valid_words:
            return False, f"word {w!r} not in answers({n})"
    covered: set[int] = set()
    spelled: list[str] = []
    for path in solution:
        if len(path) != n or len(set(path)) != n:
            return False, "invalid path length or repeated cell"
        for i in range(n - 1):
            a, b = path[i], path[i + 1]
            ra, ca = divmod(a, n)
            rb, cb = divmod(b, n)
            if abs(ra - rb) + abs(ca - cb) != 1:
                return False, f"non-adjacent step {a} -> {b}"
        if covered.intersection(path):
            return False, "overlapping word paths"
        covered.update(path)
        spelled.append("".join(board[c] for c in path))
    if covered != set(range(n2)):
        return False, "paths do not cover full grid"
    if Counter(spelled) != Counter(words):
        return False, f"spelled words {spelled} != target {words}"
    return True, ""


def count_trails_covers(
    board: list[str] | tuple[str, ...],
    words: list[str] | tuple[str, ...],
    n: int,
    solution_cap: int = 16,
    node_limit: int = 50_000,
) -> dict[str, int | bool | float]:
    """Independent word-path cover counter for Word Trails."""
    n2 = n * n
    adj = [_ortho_neighbors(i, n) for i in range(n2)]

    # Find all simple orthogonal paths for each word
    word_paths: list[list[tuple[int, tuple[int, ...]]]] = []
    for word in words:
        paths: list[tuple[int, tuple[int, ...]]] = []

        def trace(idx: int, cell: int, mask: int, acc: list[int]) -> None:
            if idx == n:
                paths.append((mask, tuple(acc)))
                return
            target_ch = word[idx]
            for nxt in adj[cell]:
                bit = 1 << nxt
                if not (mask & bit) and board[nxt] == target_ch:
                    acc.append(nxt)
                    trace(idx + 1, nxt, mask | bit, acc)
                    acc.pop()

        first_ch = word[0]
        for start in range(n2):
            if board[start] == first_ch:
                trace(1, start, 1 << start, [start])
        word_paths.append(paths)

    total_candidate_paths = sum(len(p) for p in word_paths)
    count = 0
    nodes = 0
    capped_nodes = False
    all_mask = (1 << n2) - 1

    def dfs(occupied: int, used_words: int) -> None:
        nonlocal count, nodes, capped_nodes
        if count >= solution_cap or capped_nodes:
            return
        nodes += 1
        if nodes > node_limit:
            capped_nodes = True
            return
        if used_words == (1 << n) - 1:
            if occupied == all_mask:
                count += 1
            return

        # MRV: pick remaining word with fewest non-overlapping paths
        best_wi = -1
        best_opts: list[int] | None = None
        for wi in range(n):
            if used_words & (1 << wi):
                continue
            opts = [mask for mask, _ in word_paths[wi] if not (mask & occupied)]
            if not opts:
                return
            if best_opts is None or len(opts) < len(best_opts):
                best_wi = wi
                best_opts = opts
                if len(best_opts) == 1:
                    break

        assert best_opts is not None
        nxt_words = used_words | (1 << best_wi)
        for mask in best_opts:
            dfs(occupied | mask, nxt_words)
            if count >= solution_cap or capped_nodes:
                return

    dfs(0, 0)
    return {
        "covers": count,
        "capped_solutions": count >= solution_cap,
        "capped_nodes": capped_nodes,
        "nodes": nodes,
        "candidate_paths": total_candidate_paths,
        "avg_paths_per_word": total_candidate_paths / n if n else 0.0,
    }


# ---------------------------------------------------------------------------
# 8. Ladder (Crossclimb)
# ---------------------------------------------------------------------------


def _hamming(a: str, b: str) -> int:
    return sum(x != y for x, y in zip(a, b))


def check_ladder_induced_path(words: list[str] | tuple[str, ...]) -> tuple[bool, str]:
    """Verify words form an induced path in the 1-letter-difference graph."""
    m = len(words)
    if len(set(words)) != m:
        return False, "duplicate words in path"
    for i in range(m):
        for j in range(i + 1, m):
            d = _hamming(words[i], words[j])
            if j == i + 1 and d != 1:
                return False, f"consecutive words {words[i]}-{words[j]} differ by {d}"
            if j > i + 1 and d == 1:
                return False, f"chord between {words[i]} ({i}) and {words[j]} ({j})"
    return True, ""


def verify_ladder_solution(
    rungs: list[tuple[str, str]],
    order: list[int],
    n: int,
) -> tuple[bool, str]:
    if len(rungs) != n:
        return False, f"expected {n} rungs, got {len(rungs)}"
    clues_dict = load_ladder_clues()
    words = [w for w, _ in rungs]
    if len(set(words)) != n:
        return False, "duplicate rung words"
    for w, clue in rungs:
        if len(w) != 4 or w not in clues_dict:
            return False, f"word {w!r} not in clues.txt"
        if not clue or clue.upper() != clues_dict[w]:
            return False, f"missing or mismatched clue for {w}"
    for i in range(n - 1):
        if _hamming(words[i], words[i + 1]) != 1:
            return False, f"rungs {i} and {i+1} do not differ by 1 letter"
    ok, err = check_ladder_induced_path(words[1 : n - 1])
    if not ok:
        return False, f"middle rungs not an induced path: {err}"
    expected_middle = list(range(1, n - 1))
    if sorted(order) != expected_middle:
        return False, f"invalid middle order {order}"
    if order == expected_middle or order == expected_middle[::-1]:
        return False, "middle order starts already sorted"
    return True, ""


# ---------------------------------------------------------------------------
# 9. Five (Wordle)
# ---------------------------------------------------------------------------


def feedback_ref(answer: str, guess: str) -> list[int]:
    """Independent two-pass exact Wordle feedback reference."""
    if len(answer) != len(guess):
        raise ValueError("answer and guess must have equal length")
    n = len(answer)
    result = [0] * n
    remaining: dict[str, int] = {}
    # Pass 1: exact positional matches
    for i in range(n):
        if guess[i] == answer[i]:
            result[i] = 2
        else:
            ch = answer[i]
            remaining[ch] = remaining.get(ch, 0) + 1
    # Pass 2: misplaced matches respecting remaining multiplicity
    for i in range(n):
        if result[i] == 0:
            ch = guess[i]
            cnt = remaining.get(ch, 0)
            if cnt > 0:
                result[i] = 1
                remaining[ch] = cnt - 1
    return result


def verify_five(answer: str, n: int) -> tuple[bool, str]:
    mystery, guess = load_wordle_lists(n)
    if len(answer) != n:
        return False, f"answer length {len(answer)} != {n}"
    if answer not in mystery:
        return False, f"{answer!r} not in mystery list"
    if answer not in guess:
        return False, f"{answer!r} not in guess dictionary"
    if feedback_ref(answer, answer) != [2] * n:
        return False, "self-feedback failed"
    return True, ""


# ---------------------------------------------------------------------------
# 10. Link (Pinpoint)
# ---------------------------------------------------------------------------


def verify_link(names: list[str], examples: list[str]) -> tuple[bool, str]:
    if not names:
        return False, "empty target names"
    if len(examples) != 5:
        return False, f"expected 5 clues, got {len(examples)}"
    cleaned = [e.strip().lower() for e in examples]
    if any(not e for e in cleaned) or len(set(cleaned)) != 5:
        return False, f"clues not 5 distinct non-empty strings: {examples}"
    for alias in names:
        if not alias.strip():
            return False, "empty alias"
        if not category_match(alias, names):
            return False, f"category_match failed for alias {alias!r}"
    # Verify membership in categories.txt
    cats = load_categories()
    names_tuple = tuple(names)
    ex_set = frozenset(examples)
    if not any(c_names == names_tuple and ex_set <= c_ex for c_names, c_ex in cats):
        return False, "category/clues pair not found in categories.txt"
    return True, ""


# ---------------------------------------------------------------------------
# Unified per-puzzle verifier
# ---------------------------------------------------------------------------


def verify_game(kind: str, seed: str, size: int, hard: bool) -> dict:
    """Generate and independently verify a single puzzle instance."""
    g = Game(kind, seed, {"size": size, "difficulty": "Hard" if hard else "Easy"})
    return verify_instance(g)


def verify_instance(g: Game) -> dict:
    kind, size = g.kind, g.n
    if kind == "binary":
        ok_sol, err = verify_binary_solution(g.board, g.links, g.solution, size)
        sols, nodes = solve_binary(g.board, g.links, size, limit=2)
        unique = len(sols) == 1 and sols[0] == tuple(g.solution)
        human_ok, rounds, human_sol = check_binary_human_solvable(
            g.board, g.links, size
        )
        valid = ok_sol and human_ok and human_sol == tuple(g.solution)
        if not valid and not err:
            err = "human single-step deduction failed or mismatched solution"
        return {
            "valid": valid,
            "unique": unique,
            "error": err,
            "metrics": {
                "clue_density": sum(1 for v in g.board if v) / (size * size),
                "link_count": len(g.links),
                "solver_nodes": nodes,
                "deduction_rounds": rounds,
                "blanks": g.board.count(0),
                "human_solvable": int(human_ok),
            },
        }

    if kind == "sudoku":
        ok_sol, err = verify_sudoku_solution(g.board, g.solution, size)
        sols, nodes = solve_sudoku_dlx(g.board, size, limit=2)
        unique = len(sols) == 1 and sols[0] == tuple(g.solution)
        rounds, singles_left = _sudoku_singles_rounds(g.board, size)
        valid = ok_sol and len(sols) >= 1
        return {
            "valid": valid,
            "unique": unique,
            "error": err,
            "metrics": {
                "clue_density": sum(1 for v in g.board if v) / (size * size),
                "solver_nodes": nodes,
                "deduction_rounds": rounds,
                "blanks": g.board.count(0),
                "singles_unsolved": singles_left,
            },
        }

    if kind == "crowns":
        ok_sol, err = verify_crowns_solution(g.regions, g.solution, size)
        sols, nodes = solve_crowns(g.regions, size, limit=2)
        unique = len(sols) == 1 and sols[0] == tuple(g.solution)
        forced, open_cells = _crowns_forced_singles(g.regions, size)
        min_reg = min(Counter(g.regions).values())
        valid = ok_sol and len(sols) >= 1
        return {
            "valid": valid,
            "unique": unique,
            "error": err,
            "metrics": {
                "solver_nodes": nodes,
                "forced_singles": forced,
                "open_cells": open_cells,
                "min_region_size": min_reg,
            },
        }

    if kind == "patches":
        ok_sol, err = verify_patches_solution(g.labels, g.solution, size)
        sols, nodes, avg_opts = solve_patches(g.labels, size, limit=2)
        sol_set = set(g.solution)
        unique = len(sols) == 1 and set(sols[0]) == sol_set
        hidden_shapes = sum(1 for _, mark in g.labels.values() if not mark)
        valid = ok_sol and len(sols) >= 1
        return {
            "valid": valid,
            "unique": unique,
            "error": err,
            "metrics": {
                "clue_density": len(g.labels) / (size * size),
                "clue_count": len(g.labels),
                "hidden_shapes": hidden_shapes,
                "solver_nodes": nodes,
                "avg_options": avg_opts,
            },
        }

    if kind == "circuit":
        ok_sol, err = verify_circuit_solution(g.solution, g.labels, g.walls, size)
        stats = count_circuit_paths(g.labels, g.walls, size)
        found = int(stats["solutions"])
        capped = bool(stats["capped_nodes"])
        # When the node cap stops the search, ``found`` is only what the DFS
        # reached first. The generated path was checked independently above,
        # so a verified puzzle has at least one solution whatever the DFS saw.
        sol_count = max(found, 1) if (capped and ok_sol) else found
        valid = ok_sol and (found >= 1 or capped)
        return {
            "valid": valid,
            "unique": found == 1 and not capped,
            "error": err,
            "metrics": {
                "checkpoints": len(g.labels),
                "walls": len(g.walls),
                "path_turns": _path_turns(g.solution),
                "solution_count": sol_count,
                "solutions_found": found,
                "capped_solutions": int(bool(stats["capped_solutions"])),
                "capped_nodes": int(bool(stats["capped_nodes"])),
                "solver_nodes": int(stats["nodes"]),
                "branching_factor": float(stats["avg_branching"]),
            },
        }

    if kind == "fusion":
        ok_sol, err = verify_fusion_solution(g.board, g.solution, size)
        dfs_stats = solve_fusion_dfs(g.board, size)
        valid = ok_sol and (bool(dfs_stats["solved"]) or bool(dfs_stats["hit_limit"]))
        return {
            "valid": valid,
            "unique": None,  # Fusion measures solvability, not unique move order
            "error": err,
            "metrics": {
                "clue_density": sum(1 for v in g.board if v) / (size * size),
                "moves": len(g.solution),
                "has_operator": int(any(v < 0 for v in g.board)),
                "dfs_solved": int(bool(dfs_stats["solved"])),
                "dfs_hit_limit": int(bool(dfs_stats["hit_limit"])),
                "solver_nodes": int(dfs_stats["nodes"]),
                "dead_end_rate": float(dfs_stats["dead_end_rate"]),
                "branching_factor": float(dfs_stats["avg_branching"]),
            },
        }

    if kind == "trails":
        ok_sol, err = verify_trails_solution(g.board, g.words, g.solution, size)
        cov = count_trails_covers(g.board, g.words, size)
        covers = int(cov["covers"])
        valid = ok_sol and (covers >= 1 or bool(cov["capped_nodes"]))
        total_turns = sum(_path_turns(p) for p in g.solution)
        distinct_letters = len(set("".join(g.words)))
        return {
            "valid": valid,
            "unique": covers == 1 and not bool(cov["capped_nodes"]),
            "error": err,
            "metrics": {
                "path_turns": total_turns,
                "distinct_letters": distinct_letters,
                "cover_count": covers,
                "capped_solutions": int(bool(cov["capped_solutions"])),
                "capped_nodes": int(bool(cov["capped_nodes"])),
                "solver_nodes": int(cov["nodes"]),
                "avg_paths_per_word": float(cov["avg_paths_per_word"]),
            },
        }

    if kind == "ladder":
        ok_sol, err = verify_ladder_solution(g.rungs, g.order, size)
        disorder = sum(
            abs(g.order[i] - g.order[i + 1]) > 1 for i in range(len(g.order) - 1)
        )
        return {
            "valid": ok_sol,
            "unique": ok_sol,  # Induced path => unique middle order up to reversal
            "error": err,
            "metrics": {
                "middle_rungs": size - 2,
                "order_disorder": disorder,
            },
        }

    if kind == "five":
        ok_sol, err = verify_five(g.answer, size)
        return {
            "valid": ok_sol,
            "unique": None,  # One stored target does not establish logical uniqueness.
            "error": err,
            "metrics": {
                "distinct_letters": len(set(g.answer)),
                "vowels": sum(ch in "AEIOU" for ch in g.answer),
            },
        }

    if kind == "link":
        ok_sol, err = verify_link(g.names, g.examples)
        return {
            "valid": ok_sol,
            "unique": None,
            "error": err,
            "metrics": {
                "alias_count": len(g.names),
                "clue_count": len(g.examples),
                "answer_len": len(g.names[0]),
            },
        }

    raise ValueError(f"Unknown game kind: {kind}")


# ---------------------------------------------------------------------------
# Aggregation and reporting
# ---------------------------------------------------------------------------


def difficulty_error(g: Game, metrics: dict, easy: dict | None) -> str:
    """Check the documented mode mechanics, including ties in best-of-N ratings.

    For Hard, easy contains the independently measured metrics for the same
    size and seed. This is a generator contract, not a human difficulty scale.
    """
    kind, n = g.kind, g.n
    if kind == "patches":
        if not g.hard and metrics["hidden_shapes"]:
            return "Easy hides a shape"
        if g.hard:
            for pos, (area, mark) in g.labels.items():
                if mark:
                    relaxed = {**g.labels, pos: (area, "")}
                    if len(solve_patches(relaxed, n)[0]) == 1:
                        return f"redundant shape at cell {pos}"
    elif kind == "fusion":
        if g.board.count(0) != (0 if g.hard else 2):
            return "wrong number of holes"
        if [v for v in g.board if v < 0] != ([] if g.hard else [-1]):
            return "wrong operator tiles"
    elif kind in ("ladder", "link"):
        # Render to a memory buffer. These promises concern visible hints.
        from boredom.screen import Canvas

        canvas = Canvas(100, 40, "Midnight", "Sky", "Text")
        if kind == "ladder":
            g.stage = "ends"
            g.order = g.middle[:]
        canvas.words(g)
        lines = ["".join(cell[0] for cell in row) for row in canvas.rows]
        if kind == "link":
            visible = any(f"{len(g.names[0])} letters" in line for line in lines)
            if not visible:
                return "missing answer length"
        else:
            for _, clue in (g.rungs[0], g.rungs[-1]):
                if g.hard:
                    clue = "".join("·" if c.lower() in "aeiou" else c for c in clue)
                if not any(clue in line for line in lines):
                    return f"incorrect end clue presentation: {clue}"
    elif kind == "five":
        # Submit a legal guess with a green, then violate it with another
        # dictionary word. The actual target must still be playable.
        words = sorted_guesses(n)
        first = next(w for w in words if w != g.answer and w[0] == g.answer[0])
        second = next(w for w in words if w[0] != g.answer[0])
        for word in (first, second):
            g.entry = word
            g.submit()
        if g.guesses != ([first] if g.hard else [first, second]):
            return "previous hits enforced at wrong level"
        g.entry = g.answer
        g.submit()
        if g.outcome != "won":
            return "target rejected after previous hits"

    if g.hard and easy is not None:
        # The first candidate is shared. Hard can retain that candidate, so
        # requiring a strict increase would incorrectly reject legitimate ties.
        def rating(m):
            if kind == "binary":
                return 3 * m["deduction_rounds"] + m["blanks"] - m["link_count"]
            if kind == "sudoku":
                return m["deduction_rounds"] + 2 * m["singles_unsolved"] + m["blanks"]
            if kind == "crowns":
                return m["open_cells"], m["min_region_size"]
            if kind == "ladder":
                return m["order_disorder"]
            return 0

        if rating(metrics) < rating(easy):
            return f"Hard rating {rating(metrics)} below Easy {rating(easy)}"
        if kind in ("trails", "circuit") and metrics["path_turns"] < easy["path_turns"]:
            return "Hard has fewer turns"
        if kind == "circuit" and metrics["checkpoints"] > easy["checkpoints"]:
            return "Hard has more checkpoints"
        if kind == "trails" and metrics["distinct_letters"] > easy["distinct_letters"]:
            return "Hard has fewer shared letters"
    return ""


@lru_cache
def sorted_guesses(n: int) -> list[str]:
    return sorted(load_wordle_lists(n)[1])


def _percentile(sorted_vals: list[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    if len(sorted_vals) == 1:
        return float(sorted_vals[0])
    idx = (len(sorted_vals) - 1) * pct
    lo = math.floor(idx)
    hi = math.ceil(idx)
    if lo == hi:
        return float(sorted_vals[lo])
    return float(sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * (idx - lo))


def _summarize_values(vals: list[float]) -> dict[str, float]:
    s = sorted(float(v) for v in vals)
    return {
        "median": statistics.median(s),
        "p25": _percentile(s, 0.25),
        "p75": _percentile(s, 0.75),
        "min": s[0],
        "max": s[-1],
        "mean": sum(s) / len(s),
    }


def run_suite(
    games: tuple[str, ...] = ALL_GAMES,
    seeds_override: int | None = None,
    quick: bool = False,
    dates: int = 0,
    check_difficulty: bool = False,
) -> dict:
    """Run independent verification across games, sizes, and difficulties."""
    if not games:
        raise ValueError("select at least one game")
    if dates < 0 or (seeds_override is not None and seeds_override < 1):
        raise ValueError("seeds_override must be >= 1 and dates must be >= 0")
    t0 = time.perf_counter()
    results: list[dict] = []
    failures: list[dict] = []

    for kind in games:
        for size in SIZES[kind]:
            easy_metrics = {}
            for level in LEVELS:
                hard = level == "Hard"
                if seeds_override is not None:
                    n_seeds = seeds_override
                elif quick:
                    n_seeds = QUICK_SEEDS.get((kind, size, level), 4)
                else:
                    n_seeds = DEFAULT_SEEDS.get((kind, size, level), 100)

                valid_count = 0
                unique_count = 0
                unique_applicable = False
                metric_lists: dict[str, list[float]] = {}
                mode_t0 = time.perf_counter()

                seeds = [f"verify-{i}" for i in range(n_seeds)]
                seeds.extend((date(2025, 1, 1) + timedelta(days=i)).isoformat()
                             for i in range(dates))
                n_seeds = len(seeds)
                difficulty_failures = 0
                for seed in seeds:
                    game = Game(kind, seed, {"size": size, "difficulty": level})
                    res = verify_instance(game)
                    if check_difficulty:
                        error = difficulty_error(game, res["metrics"], easy_metrics.get(seed))
                        if not hard:
                            easy_metrics[seed] = res["metrics"]
                        if error:
                            difficulty_failures += 1
                            failures.append({
                                "game": kind, "size": size, "difficulty": level,
                                "seed": seed, "error": error,
                            })
                    if res["valid"]:
                        valid_count += 1
                    else:
                        failures.append(
                            {
                                "game": kind,
                                "size": size,
                                "difficulty": level,
                                "seed": seed,
                                "error": res["error"] or "invalid puzzle",
                            }
                        )
                    if res["unique"] is not None:
                        unique_applicable = True
                        if res["unique"]:
                            unique_count += 1
                        elif kind in ("binary", "sudoku", "crowns", "ladder") or (
                            kind == "patches" and hard
                        ):
                            failures.append(
                                {
                                    "game": kind,
                                    "size": size,
                                    "difficulty": level,
                                    "seed": seed,
                                    "error": "non-unique solution where uniqueness is required",
                                }
                            )
                    for mk, mv in res["metrics"].items():
                        metric_lists.setdefault(mk, []).append(float(mv))

                elapsed_s = time.perf_counter() - mode_t0
                metrics_summary = {
                    mk: _summarize_values(mvals)
                    for mk, mvals in metric_lists.items()
                }
                row = {
                    "game": kind,
                    "size": size,
                    "difficulty": level,
                    "seeds": n_seeds,
                    "valid": valid_count,
                    "difficulty_failures": difficulty_failures if check_difficulty else None,
                    "valid_pct": 100.0 * valid_count / n_seeds if n_seeds else 0.0,
                    "unique": unique_count if unique_applicable else None,
                    "unique_pct": (
                        100.0 * unique_count / n_seeds
                        if unique_applicable and n_seeds
                        else None
                    ),
                    # Seeds where a bounded search stopped at its node cap.
                    # Validity still holds through the independently checked
                    # generated solution; uniqueness is then undecided and is
                    # counted as not unique.
                    "capped": int(
                        sum(metric_lists.get("capped_nodes", []))
                        + sum(metric_lists.get("dfs_hit_limit", []))
                    ),
                    "elapsed_s": round(elapsed_s, 3),
                    "metrics": metrics_summary,
                }
                results.append(row)

    total_elapsed = time.perf_counter() - t0
    return {
        "meta": {
            "python": platform.python_version(),
            "platform": platform.platform(),
            "quick": quick,
            "dates": dates,
            "check_difficulty": check_difficulty,
            "seeds_override": seeds_override,
            "total_elapsed_s": round(total_elapsed, 3),
        },
        "results": results,
        "failures": failures,
    }


def _fmt_med_iqr(stat: dict[str, float], decimals: int = 1) -> str:
    fmt = f"{{:.{decimals}f}}"
    return f"{fmt.format(stat['median'])} ({fmt.format(stat['p25'])}–{fmt.format(stat['p75'])})"


def format_markdown_report(suite: dict) -> str:
    lines = []
    lines.append("### Verification Matrix")
    lines.append("")
    lines.append(
        "| Game | Size | Diff | Seeds | Valid % | Unique % | Capped | Key Metric (Median, IQR) |"
    )
    lines.append("| --- | ---: | --- | ---: | ---: | ---: | ---: | --- |")
    for row in suite["results"]:
        uniq = f"{row['unique_pct']:.1f}%" if row["unique_pct"] is not None else "n/a"
        m = row["metrics"]
        kind = row["game"]
        if kind == "binary":
            key = f"clues {m['clue_density']['median']*100:.1f}%, rounds {_fmt_med_iqr(m['deduction_rounds'], 1)}, nodes {_fmt_med_iqr(m['solver_nodes'], 0)}"
        elif kind == "sudoku":
            key = f"clues {m['clue_density']['median']*100:.1f}%, DLX nodes {_fmt_med_iqr(m['solver_nodes'], 0)}"
        elif kind == "crowns":
            key = f"nodes {_fmt_med_iqr(m['solver_nodes'], 0)}, forced {_fmt_med_iqr(m['forced_singles'], 1)}"
        elif kind == "patches":
            key = f"clues {_fmt_med_iqr(m['clue_count'], 0)}, hidden shapes {_fmt_med_iqr(m['hidden_shapes'], 0)}, nodes {_fmt_med_iqr(m['solver_nodes'], 0)}"
        elif kind == "circuit":
            key = f"turns {_fmt_med_iqr(m['path_turns'], 0)}, sols {_fmt_med_iqr(m['solution_count'], 0)}, nodes {_fmt_med_iqr(m['solver_nodes'], 0)}"
        elif kind == "fusion":
            key = f"moves {_fmt_med_iqr(m['moves'], 0)}, DFS nodes {_fmt_med_iqr(m['solver_nodes'], 0)}, dead-end {m['dead_end_rate']['median']*100:.1f}%"
        elif kind == "trails":
            key = f"turns {_fmt_med_iqr(m['path_turns'], 0)}, distinct letters {_fmt_med_iqr(m['distinct_letters'], 0)}, covers {_fmt_med_iqr(m['cover_count'], 0)}"
        elif kind == "ladder":
            key = f"disorder {_fmt_med_iqr(m['order_disorder'], 0)}"
        elif kind == "five":
            key = f"distinct letters {_fmt_med_iqr(m['distinct_letters'], 0)}"
        else:
            key = f"aliases {_fmt_med_iqr(m['alias_count'], 0)}"
        lines.append(
            f"| {kind} | {row['size']} | {row['difficulty']} | {row['seeds']} "
            f"| {row['valid_pct']:.1f}% | {uniq} | {row.get('capped', 0)} | {key} |"
        )
    lines.append("")
    if suite["meta"].get("check_difficulty"):
        lines.append("Difficulty mismatches by mode")
        lines.append("")
        for row in suite["results"]:
            if row["difficulty_failures"]:
                lines.append(
                    f"- {row['game']} {row['size']} {row['difficulty']} "
                    f"{row['difficulty_failures']}/{row['seeds']}"
                )
        lines.append("")
    lines.append(
        f"Total elapsed: {suite['meta']['total_elapsed_s']:.2f}s | Failures: {len(suite['failures'])}"
    )
    return "\n".join(lines)


def render_patches_tiling(
    labels: dict[int, tuple[int | None, str]],
    pieces: tuple[frozenset[int], ...] | list[frozenset[int]],
    n: int,
) -> str:
    """Render a tiling as a letter grid (one letter per piece) plus clue legend."""
    owner = ["?"] * (n * n)
    ordered = sorted(pieces, key=min)
    for idx, piece in enumerate(ordered):
        for cell in piece:
            owner[cell] = chr(ord("A") + idx)
    rows = [" ".join(owner[r * n : (r + 1) * n]) for r in range(n)]
    legend = []
    for idx, piece in enumerate(ordered):
        clue = next(c for c in piece if c in labels)
        area, mark = labels[clue]
        _, w, h = _rect_geometry(piece, n)
        legend.append(
            f"{chr(ord('A') + idx)}: clue r{clue // n}c{clue % n} "
            f"(area {'?' if area is None else area}, shape {mark or '?'}) -> {h}x{w}"
        )
    return "\n".join(rows + legend)


def explain(kind: str, seed: str, size: int, hard: bool, difficulty: bool = False) -> str:
    g = Game(kind, seed, {"size": size, "difficulty": "Hard" if hard else "Easy"})
    res = verify_instance(g)
    out = [
        f"{kind} {size}x{size} {'Hard' if hard else 'Easy'} seed={seed!r}",
        f"valid={res['valid']} unique={res['unique']} error={res['error']!r}",
        "metrics=" + json.dumps(res["metrics"], sort_keys=True),
    ]
    if difficulty:
        easy = verify_game(kind, seed, size, False)["metrics"] if hard else None
        out.append("difficulty=" + (difficulty_error(g, res["metrics"], easy) or "ok"))
    if kind == "patches":
        sols, _, _ = solve_patches(g.labels, size, limit=2)
        generated = set(g.solution)
        for i, sol in enumerate(sols, 1):
            tag = "generated" if set(sol) == generated else "alternative"
            ok, err = verify_patches_solution(g.labels, sol, size)
            out.append(f"\ntiling {i} ({tag}, verifies={ok}{', ' + err if err else ''}):")
            out.append(render_patches_tiling(g.labels, sol, size))
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Independent puzzle verification suite for boredom."
    )
    parser.add_argument(
        "--seeds",
        type=int,
        default=None,
        help="Override seed count for every (game, size, difficulty) mode.",
    )
    parser.add_argument("--dates", type=int, default=0,
                        help="Also verify N consecutive daily seeds starting 2025-01-01.")
    parser.add_argument("--difficulty", action="store_true",
                        help="Check mode ratings, visible hints and gameplay restrictions.")
    parser.add_argument(
        "--quick",
        action="store_true",
        help="Fast CI verification across all games, sizes, and difficulties (<10s).",
    )
    parser.add_argument(
        "--games",
        type=str,
        default=None,
        help="Comma-separated subset of games to verify.",
    )
    parser.add_argument(
        "--json",
        dest="json_path",
        type=Path,
        default=None,
        help="Write full verification results to a JSON file.",
    )
    parser.add_argument(
        "--report",
        action="store_true",
        help="Print markdown summary tables.",
    )
    parser.add_argument(
        "--explain",
        metavar="GAME:SIZE:LEVEL:SEED",
        default=None,
        help="Verify one puzzle and print its result; Patches also prints every "
        "tiling found (up to two), e.g. patches:6:Easy:verify-40.",
    )
    args = parser.parse_args(argv)

    if args.explain is not None:
        try:
            kind, size_s, level, seed = args.explain.split(":", 3)
            size = int(size_s)
        except ValueError:
            parser.error("--explain expects GAME:SIZE:LEVEL:SEED")
        if kind not in ALL_GAMES or size not in SIZES[kind] or level not in LEVELS:
            parser.error(f"invalid --explain target: {args.explain}")
        print(explain(kind, seed, size, level == "Hard", args.difficulty))
        return 0

    games = (
        tuple(g.strip() for g in args.games.split(",") if g.strip())
        if args.games
        else ALL_GAMES
    )
    if not games:
        parser.error("select at least one game")
    for g in games:
        if g not in ALL_GAMES:
            parser.error(f"Unknown game: {g}")

    if args.dates < 0 or (args.seeds is not None and args.seeds < 1):
        parser.error("use a positive seed count and non-negative date count")
    suite = run_suite(games=games, seeds_override=args.seeds, quick=args.quick,
                      dates=args.dates, check_difficulty=args.difficulty)

    if args.json_path is not None:
        args.json_path.parent.mkdir(parents=True, exist_ok=True)
        args.json_path.write_text(json.dumps(suite, indent=2) + "\n")

    if args.report:
        print(format_markdown_report(suite))
    else:
        total_puzzles = sum(r["seeds"] for r in suite["results"])
        total_valid = sum(r["valid"] for r in suite["results"])
        print(
            f"Verified {total_puzzles} puzzles across {len(suite['results'])} modes "
            f"in {suite['meta']['total_elapsed_s']:.2f}s "
            f"({total_valid}/{total_puzzles} valid, {len(suite['failures'])} failures)"
        )
        if suite["failures"]:
            for f in suite["failures"][:10]:
                print(f"  FAIL: {f}", file=sys.stderr)

    return 1 if suite["failures"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
