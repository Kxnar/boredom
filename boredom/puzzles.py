"""Seeded puzzle factories. All choices are made from ordered collections."""

import errno
import os
from collections import Counter
from functools import lru_cache
from hashlib import sha256
from itertools import pairwise, product
from math import isqrt
from random import Random

REQUIRED_DATA = (
    "answers.txt",
    "extra_answers.txt",
    "wordle-4-guess.txt",
    "wordle-4-mystery.txt",
    "wordle-5-guess.txt",
    "wordle-5-mystery.txt",
    "wordle-6-guess.txt",
    "wordle-6-mystery.txt",
)


def _verify_data_files():
    """Fail fast at import time if any required word list is missing, without reading contents."""
    data_dir = os.path.join(os.path.dirname(__file__), "data")
    if os.path.isdir(data_dir):
        for name in REQUIRED_DATA:
            path = os.path.join(data_dir, name)
            if not os.path.isfile(path):
                raise FileNotFoundError(errno.ENOENT, os.strerror(errno.ENOENT), path)
        return
    loader = globals().get("__loader__")
    zip_files = getattr(loader, "_files", None)
    if zip_files is None:
        get_files = getattr(loader, "_get_files", None)
        if callable(get_files):
            zip_files = get_files()
    if isinstance(zip_files, dict):
        prefix = os.path.join("boredom", "data", "")
        for name in REQUIRED_DATA:
            if (prefix + name) not in zip_files and f"boredom/data/{name}" not in zip_files:
                raise FileNotFoundError(
                    errno.ENOENT, os.strerror(errno.ENOENT), f"boredom/data/{name}"
                )
        return
    root = _data()
    for name in REQUIRED_DATA:
        if not root.joinpath(name).is_file():
            raise FileNotFoundError(
                errno.ENOENT, os.strerror(errno.ENOENT), f"boredom/data/{name}"
            )


@lru_cache
def _data():
    from importlib.resources import files

    return files("boredom").joinpath("data")


_verify_data_files()


@lru_cache
def _bit_len():
    return tuple(i.bit_length() for i in range(512))


@lru_cache
def _binary_tables(n=10):
    width = max(10, n)
    limit = 1 << width
    bits_of = tuple(tuple(j for j in range(width) if m & (1 << j)) for m in range(limit))
    lsb_idx = tuple((m & -m).bit_length() - 1 if m else -1 for m in range(limit))
    return bits_of, lsb_idx


@lru_cache
def _answers_5():
    return tuple((_data() / "answers.txt").read_text().upper().split())


def __getattr__(name):
    if name == "ANSWERS":
        return _answers_5()
    if name == "DATA":
        return _data()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


@lru_cache
def answers(length):
    if length == 5:
        return _answers_5()
    return tuple(
        s
        for s in (_data() / "extra_answers.txt").read_text().upper().split()
        if len(s) == length
    )


@lru_cache
def wordle_answers(length):
    return tuple((_data() / f"wordle-{length}-mystery.txt").read_text().upper().split())


@lru_cache
def dictionary(length):
    return frozenset((_data() / f"wordle-{length}-guess.txt").read_text().upper().split())


def seeded(seed, name):
    return Random(sha256(f"boredom/1/{seed}/{name}".encode()).digest())


@lru_cache
def _neighbors_table(n):
    table = []
    for i in range(n * n):
        r, c = divmod(i, n)
        nbrs = []
        if c > 0:
            nbrs.append(i - 1)
        if c < n - 1:
            nbrs.append(i + 1)
        if r > 0:
            nbrs.append(i - n)
        if r < n - 1:
            nbrs.append(i + n)
        table.append(tuple(nbrs))
    return tuple(table)


def neighbors(i, n):
    yield from _neighbors_table(n)[i]


def edge(a, b):
    return (a, b) if a < b else (b, a)


def feedback(answer, guess):
    marks = [2 if a == b else 0 for a, b in zip(answer, guess)]
    left = Counter(a for a, m in zip(answer, marks) if not m)
    for i, g in enumerate(guess):
        if not marks[i] and left[g]:
            marks[i] = 1
            left[g] -= 1
    return marks


@lru_cache
def _lines(n):
    return tuple(tuple(range(i * n, i * n + n)) for i in range(n)) + tuple(
        tuple(range(i, n * n, n)) for i in range(n)
    )


def lines(n):
    return [list(line) for line in _lines(n)]


@lru_cache
def binary_masks(n):
    # Each bit denotes one possible complete line. Propagate cell values
    # between row and column domains, then branch on the smallest domain.
    rows = [
        s
        for s in product((1, 2), repeat=n)
        if sum(s) == n * 3 // 2
        and all(s[i] != s[i + 1] or s[i] != s[i + 2] for i in range(n - 2))
    ]
    masks = [sum(1 << k for k, row in enumerate(rows) if row[j] == 1) for j in range(n)]
    return rows, masks


@lru_cache
def _binary_meta(n):
    rows, masks = binary_masks(n)
    full = (1 << len(rows)) - 1
    masks_t = tuple(masks)
    not_masks = tuple(~m & full for m in masks_t)
    row_bits = tuple(sum((1 << j) for j, v in enumerate(r) if v == 1) for r in rows)
    return tuple(rows), masks_t, not_masks, full, _lines(n), row_bits, {}


def _line_forced(choices, masks, not_masks, n, cache):
    res = cache.get(choices)
    if res is not None:
        return res
    f1 = 0
    f2 = 0
    for j in range(n):
        if not (choices & masks[j]):
            f2 |= 1 << j
        elif not (choices & not_masks[j]):
            f1 |= 1 << j
    res = (f1, f2)
    if len(cache) < 16384:
        cache[choices] = res
    return res


def binary_search(board, links, rng=None):
    n = isqrt(len(board))
    rows, masks, not_masks, full, _, _, _ = _binary_meta(n)
    n_rows = len(rows)
    n2 = 2 * n
    domains = [full] * n2
    for i, v in enumerate(board):
        if v:
            r, c = divmod(i, n)
            domains[r] &= masks[c] if v == 1 else not_masks[c]
    for (i, j), eq in links.items():
        r, c = divmod(i, n)
        line, k = (r, c) if j == i + 1 else (n + c, r)
        diff = masks[k] ^ masks[k + 1]
        domains[line] &= (full ^ diff) if eq else diff

    def search(d, dirty):
        while dirty:
            next_dirty = 0
            p_bits = dirty
            while p_bits:
                lb = p_bits & -p_bits
                i = lb.bit_length() - 1
                p_bits ^= lb
                choices = d[i]
                if not choices:
                    return
                if i < n:
                    base = n
                    pos_m = masks[i]
                    pos_nm = not_masks[i]
                else:
                    base = 0
                    pos_m = masks[i - n]
                    pos_nm = not_masks[i - n]
                for j in range(n):
                    if not (choices & masks[j]):
                        other = base + j
                        nd = d[other] & pos_nm
                        if nd != d[other]:
                            if not nd:
                                return
                            d[other] = nd
                            next_dirty |= 1 << other
                    elif not (choices & not_masks[j]):
                        other = base + j
                        nd = d[other] & pos_m
                        if nd != d[other]:
                            if not nd:
                                return
                            d[other] = nd
                            next_dirty |= 1 << other
            dirty = next_dirty

        best_i = -1
        best_cnt = n_rows + 1
        for i, v in enumerate(d):
            if not v:
                return
            if v & (v - 1):
                cnt = v.bit_count()
                if cnt < best_cnt:
                    best_cnt = cnt
                    best_i = i
                    if cnt == 2:
                        break
        if best_i < 0:
            yield tuple(v for line in d[:n] for v in rows[line.bit_length() - 1])
            return
        v = d[best_i]
        bits = []
        while v:
            lb = v & -v
            bits.append(lb)
            v ^= lb
        if rng:
            rng.shuffle(bits)
        bit_dirty = 1 << best_i
        for bit in bits:
            trial = d[:]
            trial[best_i] = bit
            yield from search(trial, bit_dirty)

    yield from search(domains, (1 << n2) - 1)


@lru_cache
def sudoku_peers(n):
    h = isqrt(n)
    w = n // h
    units = _lines(n) + tuple(
        tuple(r * n + c for r in range(i, i + h) for c in range(j, j + w))
        for i in range(0, n, h)
        for j in range(0, n, w)
    )
    return [
        sorted(set().union(*(u for u in units if i in u)) - {i}) for i in range(n * n)
    ]


@lru_cache
def _sudoku_meta(n):
    nn = n * n
    h = isqrt(n)
    w = n // h
    bpr = n // w
    row_of = tuple(i // n for i in range(nn))
    col_of = tuple(i % n for i in range(nn))
    box_of = tuple((i // n // h) * bpr + (i % n // w) for i in range(nn))
    full = (1 << n) - 1
    digit_of = {1 << d: d + 1 for d in range(n)}
    units = _lines(n) + tuple(
        tuple(r * n + c for r in range(i, i + h) for c in range(j, j + w))
        for i in range(0, n, h)
        for j in range(0, n, w)
    )
    return row_of, col_of, box_of, full, digit_of, units


def sudokus(board, rng=None):
    b = list(board)
    n = isqrt(len(b))
    row_of, col_of, box_of, full, digit_of, _ = _sudoku_meta(n)
    rows = [0] * n
    cols = [0] * n
    boxes = [0] * n
    empties = []
    for i, v in enumerate(b):
        if v:
            bit = 1 << (v - 1)
            r = row_of[i]
            c = col_of[i]
            bx = box_of[i]
            if (rows[r] | cols[c] | boxes[bx]) & bit:
                return
            rows[r] |= bit
            cols[c] |= bit
            boxes[bx] |= bit
        else:
            empties.append(i)

    def search(rem):
        best_idx = -1
        best_avail = 0
        best_cnt = n + 1
        for idx, i in enumerate(rem):
            avail = full ^ (rows[row_of[i]] | cols[col_of[i]] | boxes[box_of[i]])
            if not avail:
                return
            cnt = avail.bit_count()
            if cnt < best_cnt:
                best_cnt = cnt
                best_idx = idx
                best_avail = avail
                if cnt == 1:
                    break
        if best_idx < 0:
            yield tuple(b)
            return
        pos = rem[best_idx]
        next_rem = rem[:best_idx] + rem[best_idx + 1 :]
        r = row_of[pos]
        c = col_of[pos]
        bx = box_of[pos]
        if rng is not None:
            opts = []
            m = best_avail
            while m:
                lb = m & -m
                opts.append(digit_of[lb])
                m ^= lb
            rng.shuffle(opts)
            for v in opts:
                bit = 1 << (v - 1)
                b[pos] = v
                rows[r] |= bit
                cols[c] |= bit
                boxes[bx] |= bit
                yield from search(next_rem)
                rows[r] ^= bit
                cols[c] ^= bit
                boxes[bx] ^= bit
        else:
            m = best_avail
            while m:
                lb = m & -m
                m ^= lb
                b[pos] = digit_of[lb]
                rows[r] |= lb
                cols[c] |= lb
                boxes[bx] |= lb
                yield from search(next_rem)
                rows[r] ^= lb
                cols[c] ^= lb
                boxes[bx] ^= lb
        b[pos] = 0

    yield from search(empties)


@lru_cache
def _sudoku_cover(n):
    """Pack exact-cover columns into an integer, n candidate bits + a guard bit each.

    A placement covers four columns: cell, row-digit, column-digit and
    box-digit. Represent it by one bit in each. Each column indexes the
    complete four-bit masks of its possible placements, so eliminating a
    conflict removes all four copies together.
    """
    row, col, box, _, _, _ = _sudoku_meta(n)
    nn = n * n
    columns = [0] * (4 * nn)
    assignments = []
    options = [-1] * (4 * nn * (n + 1))
    positions = [0] * len(columns)
    bits = []
    for i in range(nn):
        for d in range(n):
            keys = (
                i, nn + n * row[i] + d,
                2 * nn + n * col[i] + d, 3 * nn + n * box[i] + d,
            )
            bit = 0
            for key in keys:
                pos = key * (n + 1) + positions[key]
                positions[key] += 1
                options[pos] = len(assignments)
                bit |= 1 << pos
            for key in keys:
                columns[key] |= bit
            assignments.append(keys)
            bits.append(bit)
    masks = [sum(1 << (k * (n + 1) + n) for k in keys) for keys in assignments]
    keep = [
        ~(columns[a] | columns[b] | columns[c] | columns[d])
        for a, b, c, d in assignments
    ]
    low = sum(1 << (k * (n + 1)) for k in range(len(columns)))
    high = low << n
    return columns, assignments, masks, keep, low, high, options, bits


def _sudoku_clues(solution, order, n, target):
    """A new completion must differ at the clue being removed.

    Test exact cover with that one placement forbidden. The previously
    accepted deletions are still guaranteed to have a unique completion.
    """
    columns, assignments, masks, keep, low, high, options, bits = _sudoku_cover(n)
    originals = [i * n + value - 1 for i, value in enumerate(solution)]
    full = (1 << n) - 1

    def alternative(available, needed):
        while needed:
            # Subtract one per column. A guard bit clears iff that column was
            # empty. Clear one candidate per column and repeat for singles.
            reduced = (available | high) - low
            if reduced & needed != needed:
                return False
            fewer = available & reduced
            reduced = (fewer | high) - low
            forced = needed & ~reduced
            if forced:
                while forced:
                    start = forced.bit_length() - 1 - n
                    choices = (available >> start) & full
                    if not choices:
                        return False
                    move = options[start + choices.bit_length() - 1]
                    available &= keep[move]
                    needed ^= masks[move]
                    forced &= needed
                continue
            # Branch on a pair if possible.
            fewer &= reduced
            branch = (needed & ~((fewer | high) - low)) or needed
            start = branch.bit_length() - 1 - n
            choices = (available >> start) & full
            while choices:
                idx = choices.bit_length() - 1
                choices ^= 1 << idx
                move = options[start + idx]
                remaining = needed ^ masks[move]
                allowed = available & keep[move]
                if not choices:
                    available, needed = allowed, remaining
                    break
                if alternative(allowed, remaining):
                    return True
        return True

    board = list(solution)
    cells = rows = cols = boxes = released = 0
    blanks = 0
    for i in order:
        original = originals[i]
        a, b, c, d = assignments[original]
        # Intersect the four sets of released constraints. A placement
        # survives only if it conflicts with no remaining given.
        new_cells = cells | (columns[a] ^ bits[original])
        new_rows = rows | columns[b]
        new_cols = cols | columns[c]
        new_boxes = boxes | columns[d]
        available = new_cells & new_rows & new_cols & new_boxes
        if (
            available & columns[a] and available & columns[b]
            and available & columns[c] and available & columns[d]
            and alternative(available, released | masks[original])
        ):
            continue
        released |= masks[original]
        cells, rows, cols, boxes = new_cells | bits[original], new_rows, new_cols, new_boxes
        board[i] = 0
        blanks += 1
        if blanks == target:
            break
    return board


def fill_grid(rng, binary, n=6, hard=False):
    if binary:
        return binary_grid(rng, n, hard)
    return rated_sudoku(rng, n, hard)


def binary_deductions(board, links):
    """Yield only single-line deductions, without branching or reading the answer.

    Every remaining pattern on a line must agree on a square before it is
    filled. Additional correct moves only narrow the possible patterns.
    """
    n = isqrt(len(board))
    _, masks, not_masks, full, units, _, _ = _binary_meta(n)
    possible = [full] * (2 * n)
    for (i, j), same in links.items():
        r, c = divmod(i, n)
        line, k = (r, c) if j == i + 1 else (n + c, r)
        diff = masks[k] ^ masks[k + 1]
        possible[line] &= (full ^ diff) if same else diff
    work = list(board)
    pending = (1 << (2 * n)) - 1
    while pending:
        p_bits = pending
        pending = 0
        moves = {}
        while p_bits:
            lb = p_bits & -p_bits
            k = lb.bit_length() - 1
            p_bits ^= lb
            cells = units[k]
            choices = possible[k]
            for j, i in enumerate(cells):
                v = work[i]
                if v:
                    choices &= masks[j] if v == 1 else not_masks[j]
            if not choices:
                return
            possible[k] = choices
            for j, i in enumerate(cells):
                if work[i]:
                    continue
                if not (choices & masks[j]):
                    moves[i] = (2, k)
                elif not (choices & not_masks[j]):
                    moves[i] = (1, k)
        if not moves:
            return
        yield moves
        for i, (value, k) in moves.items():
            work[i] = value
            pending |= 1 << (n + i % n if k < n else i // n)


def binary_hint(board, links):
    n = isqrt(len(board))
    moves = next(binary_deductions(board, links), {})
    for (a, b), same in links.items():
        if bool(board[a]) != bool(board[b]):
            i, j = (b, a) if board[a] else (a, b)
            if i in moves:
                return (
                    i,
                    moves[i][0],
                    ("match " if same else "opposite of ") + square(j, n),
                )
    units = _lines(n)
    for i, (value, k) in moves.items():
        line = units[k]
        name = f"row {k + 1}" if k < n else f"column {chr(65 + k - n)}"
        if sum(board[j] == 3 - value for j in line) == n // 2:
            return i, value, name + " has its quota"
        for start in range(n - 2):
            group = line[start : start + 3]
            if i in group and sum(board[j] == 3 - value for j in group) == 2:
                return i, value, "avoid three in " + name
    if moves:
        i, (v, k) = next(iter(moves.items()))
        name = f"row {k + 1}" if k < n else f"column {chr(65 + k - n)}"
        return i, v, "all legal patterns in " + name


def square(i, n):
    return f"{chr(65 + i % n)}{i // n + 1}"


def _binary_recover(n, blanks, forced, target, required):
    """Can deductions recover the removed clue or both ends of a removed link?

    The previous puzzle was deduction-solvable. Once the missing information
    is forced, monotonicity guarantees the rest of that proof still works.
    Values always agree with the known solution, so only track blank positions.
    """
    bits_of, _ = _binary_tables(n)
    empty = blanks[:]
    pending = (1 << n) - 1
    other = pending
    base = 0
    while pending:
        for k in bits_of[pending]:
            line = base + k
            em = empty[line]
            if not em:
                continue
            fixed = forced[line][em]
            if fixed:
                empty[line] ^= fixed
                if not (empty[target] & required):
                    return True
                other |= fixed
                bit = 1 << k
                for j in bits_of[fixed]:
                    empty[n - base + j] ^= bit
        pending, other = other, 0
        base = n - base
    return not (empty[target] & required)


class _ForcedCells(dict):
    """Memoize deductions for one solution line and one set of link constraints."""

    def __init__(self, n, domains, links):
        self.full = (1 << n) - 1
        self.domains = domains
        self.links = links
        self.bits = _binary_tables(n)[0]
        _, self.masks, self.inverse, _, _, _, self.cache = _binary_meta(n)

    def __missing__(self, em):
        choices = self.links
        for j in self.bits[self.full ^ em]:
            choices &= self.domains[j]
        if choices & (choices - 1):
            a, b = _line_forced(choices, self.masks, self.inverse, len(self.domains), self.cache)
            fixed = (a | b) & em
        else:
            fixed = em
        self[em] = fixed
        return fixed


def _deduction_rating_fast(board, n, link_possible, n_links, zeros):
    """Exact wave-count equivalent of deduction_rating using cached line masks."""
    _, masks, not_masks, _, _, row_bits, cache = _binary_meta(n)
    n2 = 2 * n
    nn = n * n
    possible = link_possible[:]
    empty_mask = [0] * n2
    for r in range(n):
        base = r * n
        pr = possible[r]
        er = 0
        for c in range(n):
            v = board[base + c]
            if v:
                if v == 1:
                    pr &= masks[c]
                    possible[n + c] &= masks[r]
                else:
                    pr &= not_masks[c]
                    possible[n + c] &= not_masks[r]
            else:
                er |= 1 << c
                empty_mask[n + c] |= 1 << r
        if not pr:
            return 0
        possible[r] = pr
        empty_mask[r] = er
    for k in range(n, n2):
        if not possible[k]:
            return 0

    left = zeros
    rounds = 0
    pending = (1 << n2) - 1
    while pending and left:
        p_bits = pending
        pending = 0
        wave = []
        seen = 0
        while p_bits:
            lb = p_bits & -p_bits
            k = lb.bit_length() - 1
            p_bits ^= lb
            em = empty_mask[k]
            if not em:
                continue
            choices = possible[k]
            if not (choices & (choices - 1)):
                rb = row_bits[choices.bit_length() - 1]
                f1 = rb & em
                f2 = em ^ f1
            else:
                a1, a2 = _line_forced(choices, masks, not_masks, n, cache)
                f1 = a1 & em
                f2 = a2 & em
            if not (f1 | f2):
                continue
            if k < n:
                r = k
                base = r * n
                while f1:
                    jb = f1 & -f1
                    c = jb.bit_length() - 1
                    f1 ^= jb
                    cell_bit = 1 << (base + c)
                    if not (seen & cell_bit):
                        seen |= cell_bit
                        wave.append((r, c, 1))
                while f2:
                    jb = f2 & -f2
                    c = jb.bit_length() - 1
                    f2 ^= jb
                    cell_bit = 1 << (base + c)
                    if not (seen & cell_bit):
                        seen |= cell_bit
                        wave.append((r, c, 2))
            else:
                c = k - n
                while f1:
                    jb = f1 & -f1
                    r = jb.bit_length() - 1
                    f1 ^= jb
                    cell_bit = 1 << (r * n + c)
                    if not (seen & cell_bit):
                        seen |= cell_bit
                        wave.append((r, c, 1))
                while f2:
                    jb = f2 & -f2
                    r = jb.bit_length() - 1
                    f2 ^= jb
                    cell_bit = 1 << (r * n + c)
                    if not (seen & cell_bit):
                        seen |= cell_bit
                        wave.append((r, c, 2))
        if not wave:
            return 0
        rounds += 1
        left -= len(wave)
        for r, c, val in wave:
            empty_mask[r] ^= 1 << c
            empty_mask[n + c] ^= 1 << r
            pr = possible[r]
            pc = possible[n + c]
            if val == 1:
                npr = pr & masks[c]
                npc = pc & masks[r]
            else:
                npr = pr & not_masks[c]
                npc = pc & not_masks[r]
            if not npr or not npc:
                return 0
            if npr != pr:
                possible[r] = npr
                if empty_mask[r]:
                    pending |= 1 << r
            if npc != pc:
                possible[n + c] = npc
                if empty_mask[n + c]:
                    pending |= 1 << (n + c)
    if left:
        return 0
    return rounds * 3 + zeros - n_links + nn


def binary_grid(rng, n, hard):
    nbrs = _neighbors_table(n)
    edges = [(i, j) for i in range(n * n) for j in nbrs[i] if i < j]
    _, masks, not_masks, full, _, _, _ = _binary_meta(n)
    target_zeros = 30 if n == 6 else int(n * n * 0.68)
    best = None
    for _ in range(4 if hard else 1):
        solution = next(binary_search([0] * (n * n), {}, rng))
        board = list(solution)
        links = {
            (i, j): solution[i] == solution[j]
            for i, j in rng.sample(edges, n * n // 4 + 1)
        }
        # Precompute per-line link constraints and maintain line domains incrementally.
        link_info = {}
        link_possible = [full] * (2 * n)
        for edge_key, eq in links.items():
            i, j = edge_key
            r, c = divmod(i, n)
            line, k = (r, c) if j == i + 1 else (n + c, r)
            diff = masks[k] ^ masks[k + 1]
            m = (full ^ diff) if eq else diff
            link_info[edge_key] = (line, m)
            link_possible[line] &= m
        forced = []
        for line, cells in enumerate(_lines(n)):
            domains = [masks[j] if solution[i] == 1 else not_masks[j]
                       for j, i in enumerate(cells)]
            forced.append(_ForcedCells(n, domains, link_possible[line]))
        blanks = [0] * (2 * n)
        zeros = 0
        for i in rng.sample(range(n * n), n * n):
            r, c = divmod(i, n)
            rb, cb = 1 << r, 1 << c
            blanks[r] |= cb
            blanks[n + c] |= rb
            if (forced[r][blanks[r]] & cb or forced[n + c][blanks[n + c]] & rb
                    or _binary_recover(n, blanks, forced, r, cb)):
                board[i] = 0
                zeros += 1
                if not hard and zeros >= target_zeros:
                    break
            else:
                blanks[r] ^= cb
                blanks[n + c] ^= rb
        if hard:
            for edge_key in list(links):
                eq = links.pop(edge_key)
                line, _ = link_info[edge_key]
                new_lp = full
                for ek in links:
                    ln, m = link_info[ek]
                    if ln == line:
                        new_lp &= m
                old = forced[line]
                forced[line] = _ForcedCells(n, old.domains, new_lp)
                i, j = edge_key
                ends = 3 << (i % n if j == i + 1 else i // n)
                if _binary_recover(n, blanks, forced, line, ends):
                    link_possible[line] = new_lp
                else:
                    links[edge_key] = eq
                    forced[line] = old
        score = _deduction_rating_fast(board, n, link_possible, len(links), zeros)
        if best is None or score > best[0]:
            best = score, (board, solution, links)
    return best[1]


def deduction_rating(board, links):
    n = isqrt(len(board))
    _, masks, _, full, _, _, _ = _binary_meta(n)
    link_possible = [full] * (2 * n)
    for (i, j), same in links.items():
        r, c = divmod(i, n)
        line, k = (r, c) if j == i + 1 else (n + c, r)
        diff = masks[k] ^ masks[k + 1]
        link_possible[line] &= (full ^ diff) if same else diff
    return _deduction_rating_fast(board, n, link_possible, len(links), board.count(0))


@lru_cache
def rosters(n):
    res = []
    cells = [0] * n

    def bt(r, used, prev):
        if r == n:
            res.append(tuple(cells))
            return
        base = r * n
        for c in range(n):
            bit = 1 << c
            if not (used & bit) and abs(c - prev) > 1:
                cells[r] = base + c
                bt(r + 1, used | bit, c)

    for c in range(n):
        cells[0] = c
        bt(1, 1 << c, c)
    return res


@lru_cache
def roster_masks(n):
    masks = [0] * (n * n)
    bit = 1
    for placement in rosters(n):
        for cell in placement:
            masks[cell] |= bit
        bit <<= 1
    return masks


@lru_cache
def _crowns_cache(n):
    cands = tuple(rosters(n))
    nn = n * n
    # One immutable frontier entry per (destination, region). Reuse entries
    # across failed maps instead of packing and unpacking them on every draw.
    neighbors = _neighbors_table(n)
    edges = []
    for k in range(n):
        entries = [(i, k) for i in range(nn)]
        edges.append([tuple(entries[j] for j in row) for row in neighbors])
    swaps2 = [None] * len(cands)
    return cands, nn, edges, swaps2


def _build_swaps2(ans, n):
    s = []
    cols = [c % n for c in ans]
    for r1 in range(n):
        c1 = cols[r1]
        for r2 in range(r1 + 1, n):
            c2 = cols[r2]
            if r2 == r1 + 1:
                if abs(c2 - c1) <= 1:
                    continue
                if r1 > 0 and abs(cols[r1 - 1] - c2) <= 1:
                    continue
                if r2 + 1 < n and abs(c1 - cols[r2 + 1]) <= 1:
                    continue
            else:
                if r1 > 0 and abs(cols[r1 - 1] - c2) <= 1:
                    continue
                if abs(c2 - cols[r1 + 1]) <= 1:
                    continue
                if abs(cols[r2 - 1] - c1) <= 1:
                    continue
                if r2 + 1 < n and abs(c1 - cols[r2 + 1]) <= 1:
                    continue
            s.append((r1, r2, r1 * n + c2, r2 * n + c1))
    return tuple(s)


def crowns(rng, n=7):
    # Grow connected territories from a legal placement. Reject ambiguous maps.
    candidates, nn, edges, swaps2 = _crowns_cache(n)
    n_cands = len(candidates)
    k_cands = n_cands.bit_length()
    masks = None
    bit_len = _bit_len()
    fast_rng = type(rng) is Random
    getrandbits = rng.getrandbits if fast_rng else None
    randrange = rng.randrange
    frontier = [0] * (nn * 4 + 16)
    while True:
        if fast_rng:
            idx = getrandbits(k_cands)
            while idx >= n_cands:
                idx = getrandbits(k_cands)
        else:
            idx = randrange(n_cands)
        answer = candidates[idx]
        regions = [None] * nn
        m = 0
        for k, i in enumerate(answer):
            regions[i] = k
            for entry in edges[k][i]:
                frontier[m] = entry
                m += 1
        left = nn - n
        if fast_rng:
            while left:
                kb = bit_len[m]
                r = getrandbits(kb)
                while r >= m:
                    r = getrandbits(kb)
                m -= 1
                i, k = frontier[r]
                frontier[r] = frontier[m]
                if regions[i] is None:
                    regions[i] = k
                    left -= 1
                    for entry in edges[k][i]:
                        if regions[entry[0]] is None:
                            frontier[m] = entry
                            m += 1
            while m:
                kb = bit_len[m]
                while getrandbits(kb) >= m:
                    pass
                m -= 1
        else:
            while left:
                r = randrange(m)
                m -= 1
                i, k = frontier[r]
                frontier[r] = frontier[m]
                if regions[i] is None:
                    regions[i] = k
                    left -= 1
                    for entry in edges[k][i]:
                        if regions[entry[0]] is None:
                            frontier[m] = entry
                            m += 1
            while m:
                randrange(m)
                m -= 1
        # Sound O(1) rejection: any valid 2-queen column swap preserving regions
        # guarantees a second solution distinct from answer.
        sw = swaps2[idx]
        if sw is None:
            sw = _build_swaps2(answer, n)
            swaps2[idx] = sw
        for v1, v2, c12, c21 in sw:
            a = regions[c12]
            b = regions[c21]
            if (a == v1 and b == v2) or (a == v2 and b == v1):
                break
        else:
            # A placement uses every region once iff it touches all n regions.
            if masks is None:
                masks = roster_masks(n)
            covers = [0] * n
            for i, region in enumerate(regions):
                covers[region] |= masks[i]
            remaining = covers[0]
            for covered in covers[1:]:
                remaining &= covered
            if remaining == (1 << idx):
                return regions, answer


def weave(rng, n):
    # Backbite moves randomize a serpentine path without losing any square.
    path = [
        r * n + (c if r % 2 == 0 else n - 1 - c) for r in range(n) for c in range(n)
    ]
    nbrs = _neighbors_table(n)
    steps = n * n * 4
    if type(rng) is Random and n <= 16:
        # On these boards every square fits in a byte. Byte searches and
        # reversals avoid scanning a Python object per square.
        path = bytearray(path)
        getrandbits = rng.getrandbits
        bit_len = _bit_len()
        path_index = path.index
        path_reverse = path.reverse
        for _ in range(steps):
            r = getrandbits(2)
            while r >= 2:
                r = getrandbits(2)
            if r:
                path_reverse()
            opts = nbrs[path[-1]]
            m = len(opts)
            kb = bit_len[m]
            r = getrandbits(kb)
            while r >= m:
                r = getrandbits(kb)
            k = path_index(opts[r]) + 1
            if k < len(path) - 1:
                path[k:] = path[: k - 1 : -1]
        return list(path)
    else:
        randrange = rng.randrange
        choice = rng.choice
        for _ in range(steps):
            if randrange(2):
                path.reverse()
            j = choice(nbrs[path[-1]])
            k = path.index(j) + 1
            path[k:] = path[: k - 1 : -1]
    return path


def turns(path):
    if len(path) < 3:
        return 0
    count = 0
    prev = path[1] - path[0]
    for i in range(2, len(path)):
        diff = path[i] - path[i - 1]
        if diff != prev:
            count += 1
            prev = diff
    return count


def circuit(rng, n=6, hard=False):
    path = weave(rng, n)
    if hard:
        path = max([path] + [weave(rng, n) for _ in range(12)], key=turns)
    if n == 6 and not hard:
        steps = [0] + [rng.randrange(i, i + 4) for i in range(3, 33, 5)] + [n * n - 1]
    else:
        count = max(2, n * n // (10 if hard else 5))
        steps = [0] + sorted(rng.sample(range(2, n * n - 2), count)) + [n * n - 1]
    checkpoints = {path[i]: k + 1 for k, i in enumerate(steps)}
    used = {edge(a, b) for a, b in pairwise(path)}
    nbrs = _neighbors_table(n)
    spare = [
        (i, j)
        for i in range(n * n)
        for j in nbrs[i]
        if i < j and (i, j) not in used
    ]
    return (
        path,
        checkpoints,
        set(rng.sample(spare, n + 1 if not hard else max(2, n // 2))),
    )


def rectangle(a, b, n):
    y, x = divmod(a, n)
    v, u = divmod(b, n)
    return frozenset(
        i * n + j
        for i in range(min(y, v), max(y, v) + 1)
        for j in range(min(x, u), max(x, u) + 1)
    )


PATCH_OUTLINES = {">": "▭", "^": "▯", "=": "□", "": ""}


def patch_label(clue):
    area, hint = clue
    return (str(area) if area else "") + PATCH_OUTLINES[hint] or "•"


def shape(cells, n):
    w = max(cells) % n - min(cells) % n + 1
    h = len(cells) // w
    return "=" if w == h else ">" if w > h else "^"


@lru_cache
def _rect_box(a, b, n):
    y, x = divmod(a, n)
    v, u = divmod(b, n)
    if y > v:
        y, v = v, y
    if x > u:
        x, u = u, x
    mask = 0
    cells = []
    for i in range(y, v + 1):
        base = i * n
        for j in range(x, u + 1):
            cell = base + j
            cells.append(cell)
            mask |= 1 << cell
    return mask, frozenset(cells)


@lru_cache
def _patch_starts(n):
    # The first free square is always the top-left corner of its piece.
    # Keep bottom-right corners in the original row-major sampling order.
    starts = []
    for a in range(n * n):
        ar, ac = divmod(a, n)
        choices = []
        for b in range(a + 1, n * n):
            br, bc = divmod(b, n)
            if bc >= ac and (br - ar + 1) * (bc - ac + 1) <= 6:
                choices.append(_rect_box(a, b, n))
        starts.append(choices)
    return starts


def patches(rng, n=6):
    starts = _patch_starts(n)
    remaining = (1 << (n * n)) - 1
    pieces = []
    while remaining:
        bit = remaining & -remaining
        a = bit.bit_length() - 1
        possible = [pair for pair in starts[a] if pair[0] & remaining == pair[0]]
        if possible:
            mask, piece = rng.choice(possible)
        else:
            mask, piece = bit, frozenset((a,))
        remaining ^= mask
        pieces.append(piece)
    clues = {rng.choice(sorted(p)): (len(p), shape(p, n)) for p in pieces}
    return clues, pieces


# Negative IDs keep operation tiles distinct from ordinary numbers and holes.
OPERATIONS = {-1: "×2", -2: "×4", -3: "+2"}


def fusion_tile(text):
    for key, label in OPERATIONS.items():
        if text == label.replace("×", "x"):
            return key
    if text == "":
        return 0
    if not text.isdecimal() or int(text) <= 0:
        raise ValueError("invalid tile")
    return int(text)


def merge_result(a, b):
    if not a or not b or max(a, b) < 0:
        return None
    if a == b:
        return 2 * a
    op, value = min(a, b), max(a, b)
    if op == -3:
        return value + 2
    if op in (-1, -2):
        return value * (2 if op == -1 else 4)
    return None


def fusion(rng, n=4, hard=False):
    # Reverse legal merges. A zero is a hole and -1 is a doubler.
    target = n * n - (1 if hard else 3)
    nbrs = _neighbors_table(n)
    while True:
        tiles = [0] * (n * n)
        tiles[rng.randrange(n * n)] = 2 ** (n + 3)
        moves = []
        for _ in range(target):
            opts = [
                (i, j)
                for i, v in enumerate(tiles)
                if v >= 2
                for j in nbrs[i]
                if not tiles[j]
            ]
            if not opts:
                break
            dest, src = rng.choice(opts)
            tiles[dest] //= 2
            tiles[src] = tiles[dest]
            moves.append((src, dest))
        if len(moves) == target:
            if not hard:
                tiles[moves[-1][0]] = -1
            return tiles, moves[::-1]


@lru_cache
def _categories_rows():
    return tuple((_data() / "categories.txt").read_text().strip().splitlines())


def categories(rng):
    names, examples = rng.choice(_categories_rows()).split(":")
    return names.upper().split("|"), rng.sample(examples.split(","), 5)


@lru_cache
def _ladder_data():
    clues = dict(
        s.split(":", 1) for s in (_data() / "clues.txt").read_text().upper().splitlines()
    )
    words = tuple(clues)
    buckets = {}
    for w in words:
        for k in range(len(w)):
            pat = w[:k] + "*" + w[k + 1 :]
            buckets.setdefault(pat, []).append(w)
    order = {w: idx for idx, w in enumerate(words)}
    adjacent = {}
    adjacent_sets = {}
    for w in words:
        nbrs = []
        for k in range(len(w)):
            for other in buckets[w[:k] + "*" + w[k + 1 :]]:
                if other != w:
                    nbrs.append(other)
        nbrs.sort(key=order.__getitem__)
        adjacent[w] = tuple(nbrs)
        adjacent_sets[w] = frozenset(nbrs)
    return clues, words, adjacent, adjacent_sets


def ladder(rng, n=7):
    clues, words, adjacent, adjacent_sets = _ladder_data()

    def extend(path):
        if len(path) == n:
            return path
        opts = list(adjacent[path[-1]])
        rng.shuffle(opts)
        prev = path[:-1]
        for b in opts:
            if b not in path and not any(b in adjacent_sets[a] for a in prev):
                found = extend(path + [b])
                if found:
                    return found

    for a in rng.sample(words, len(words)):
        found = extend([a])
        if found:
            return [(w, clues[w].capitalize()) for w in found]
    raise ValueError("No ladder in dictionary")


def sudoku_score(board, n):
    # Fewer simultaneous singles leave longer chains of dependent moves.
    row_of, col_of, box_of, full, _, _ = _sudoku_meta(n)
    rows = [0] * n
    cols = [0] * n
    boxes = [0] * n
    empties = []
    for i, v in enumerate(board):
        if v:
            bit = 1 << (v - 1)
            rows[row_of[i]] |= bit
            cols[col_of[i]] |= bit
            boxes[box_of[i]] |= bit
        else:
            empties.append(i)
    rounds = 0
    while empties:
        forced = []
        still = []
        for i in empties:
            avail = full ^ (rows[row_of[i]] | cols[col_of[i]] | boxes[box_of[i]])
            if avail and not (avail & (avail - 1)):
                forced.append((i, avail))
            else:
                still.append(i)
        if not forced:
            return rounds + 2 * len(empties)
        rounds += 1
        for i, bit in forced:
            rows[row_of[i]] |= bit
            cols[col_of[i]] |= bit
            boxes[box_of[i]] |= bit
        empties = still
    return rounds


def rated_sudoku(rng, n, hard):
    best = None
    nn = n * n
    target = nn if hard else (24 if n == 6 else int(nn * 0.55))
    for _ in range((4 if n <= 6 else 2) if hard else 1):
        solution = next(sudokus([0] * nn, rng))
        board = _sudoku_clues(solution, rng.sample(range(nn), nn), n, target)
        if not hard:
            return board, solution, {}
        score = sudoku_score(board, n) + board.count(0)
        if best is None or score > best[0]:
            best = score, (board, solution, {})
    return best[1]


def crown_score(regions, answer):
    # Measure how much remains once obvious single placements are exhausted.
    n = len(answer)
    open_cells = set(range(n * n))
    for _ in range(n):
        row_counts = [0] * n
        col_counts = [0] * n
        reg_counts = [0] * n
        for i in open_cells:
            row_counts[i // n] += 1
            col_counts[i % n] += 1
            reg_counts[regions[i]] += 1
        forced = None
        for q in answer:
            if q not in open_cells:
                continue
            if (
                row_counts[q // n] == 1
                or col_counts[q % n] == 1
                or reg_counts[regions[q]] == 1
            ):
                forced = q
                break
        if forced is None:
            break
        qr, qc = divmod(forced, n)
        qreg = regions[forced]
        open_cells = {
            i
            for i in open_cells
            if i // n != qr
            and i % n != qc
            and regions[i] != qreg
            and (abs(i // n - qr) > 1 or abs(i % n - qc) > 1)
        }
    return len(open_cells), min(Counter(regions).values())


def rated_crowns(rng, n, hard):
    if not hard:
        return crowns(rng, n)
    return max(
        (crowns(rng, n) for _ in range(6 if n <= 7 else 3)),
        key=lambda x: crown_score(*x),
    )


@lru_cache(maxsize=1024)
def _patch_candidates(n, i, area):
    ir, ic = divmod(i, n)
    options = []
    for w in range(1, n + 1):
        if area % w:
            continue
        h = area // w
        s = "=" if w == h else ">" if w > h else "^"
        r0 = max(0, ir - h + 1)
        r1 = min(ir, n - h)
        c0 = max(0, ic - w + 1)
        c1 = min(ic, n - w)
        for r in range(r0, r1 + 1):
            for c in range(c0, c1 + 1):
                mask, box = _rect_box(r * n + c, (r + h - 1) * n + c + w - 1, n)
                options.append((mask, s, box))
    return tuple(options)


def patch_choices(labels, n):
    labels_mask = 0
    for j in labels:
        labels_mask |= 1 << j
    groups = []
    for i, (area, mark) in labels.items():
        other = labels_mask ^ (1 << i)
        groups.append(
            [
                box
                for mask, s, box in _patch_candidates(n, i, area)
                if not (mask & other) and (not mark or s == mark)
            ]
        )
    return groups


def patch_solutions(groups):
    if not groups:
        yield []
        return
    k = min(range(len(groups)), key=lambda i: len(groups[i]))
    for box in groups[k]:
        remaining = []
        for j, opts in enumerate(groups):
            if j == k:
                continue
            filtered = [b for b in opts if not (b & box)]
            if not filtered:
                break
            remaining.append(filtered)
        else:
            for solution in patch_solutions(remaining):
                yield [box] + solution


def _patches_has_cover(groups, used=0):
    """Return True iff bitmask groups admit at least one cover disjoint from used."""
    # Propagate forced singletons iteratively before branching.
    rem = groups
    while True:
        nxt = []
        progressed = False
        best_k = -1
        best_len = 1000
        for opts in rem:
            if not used:
                cnt = len(opts)
                if cnt == 0:
                    return False
                if cnt == 1:
                    used |= opts[0]
                    progressed = True
                else:
                    if not progressed and cnt < best_len:
                        best_len = cnt
                        best_k = len(nxt)
                    nxt.append(opts)
            else:
                filtered = [b for b in opts if not (b & used)]
                cnt = len(filtered)
                if cnt == 0:
                    return False
                if cnt == 1:
                    used |= filtered[0]
                    progressed = True
                else:
                    if not progressed and cnt < best_len:
                        best_len = cnt
                        best_k = len(nxt)
                    nxt.append(filtered)
        if not nxt:
            return True
        rem = nxt
        if not progressed:
            break
    chosen = rem[best_k]
    rest = rem[:best_k] + rem[best_k + 1 :]
    for box in chosen:
        if _patches_has_cover(rest, used | box):
            return True
    return False


def _patches_unique(groups):
    """Return True iff bitmask groups admit exactly one non-overlapping cover."""
    found = 0

    def search(rem, used=0):
        nonlocal found
        while True:
            nxt = []
            progressed = False
            best_k = -1
            best_len = 1000
            for opts in rem:
                if not used:
                    cnt = len(opts)
                    if cnt == 0:
                        return
                    if cnt == 1:
                        used |= opts[0]
                        progressed = True
                    else:
                        if not progressed and cnt < best_len:
                            best_len = cnt
                            best_k = len(nxt)
                        nxt.append(opts)
                else:
                    filtered = [b for b in opts if not (b & used)]
                    cnt = len(filtered)
                    if cnt == 0:
                        return
                    if cnt == 1:
                        used |= filtered[0]
                        progressed = True
                    else:
                        if not progressed and cnt < best_len:
                            best_len = cnt
                            best_k = len(nxt)
                        nxt.append(filtered)
            if not nxt:
                found += 1
                return
            rem = nxt
            if not progressed:
                break
        chosen = rem[best_k]
        rest = rem[:best_k] + rem[best_k + 1 :]
        for box in chosen:
            search(rest, used | box)
            if found >= 2:
                return

    search(groups)
    return found == 1


def hard_patches(rng, n):
    # Hide shape cues only when the remaining clues still force a unique cover.
    best = None
    for _ in range(6):
        labels, pieces = patches(rng, n)
        labels_mask = 0
        for j in labels:
            labels_mask |= 1 << j
        keys = list(labels)
        shaped = []
        unshaped = []
        extras = []
        for i in keys:
            area, shape_hint = labels[i]
            other = labels_mask ^ (1 << i)
            all_opts = [
                (mask, s)
                for mask, s, _ in _patch_candidates(n, i, area)
                if not (mask & other)
            ]
            sh = [mask for mask, s in all_opts if not shape_hint or s == shape_hint]
            ex = [mask for mask, s in all_opts if shape_hint and s != shape_hint]
            shaped.append(sh)
            unshaped.append([mask for mask, _ in all_opts])
            extras.append(ex)
        cur = shaped[:]
        if not _patches_unique(cur):
            continue
        for idx, i in enumerate(keys):
            area, shape_hint = labels[i]
            if not shape_hint:
                continue
            ex = extras[idx]
            if not ex:
                labels[i] = (area, "")
                continue
            # Since cur currently has a unique solution, relaxing clue idx creates
            # a second solution iff some newly allowed box in ex extends to a cover.
            rest = cur[:idx] + cur[idx + 1 :]
            if not any(_patches_has_cover(rest, box) for box in ex):
                labels[i] = (area, "")
                cur[idx] = unshaped[idx]
        score = sum(len(group) - 1 for group in cur)
        if best is None or score > best[0]:
            best = score, (labels, pieces)
    return best[1] if best else hard_patches(rng, n)
