"""Seeded puzzle factories. All choices are made from ordered collections."""

from collections import Counter
from functools import lru_cache
from hashlib import sha256
from importlib.resources import files
from itertools import pairwise, permutations, product
from math import isqrt
from random import Random

DATA = files("boredom").joinpath("data")
ANSWERS = tuple((DATA / "answers.txt").read_text().upper().split())



@lru_cache
def answers(length):
    if length == 5:
        return ANSWERS
    return tuple(
        s
        for s in (DATA / "extra_answers.txt").read_text().upper().split()
        if len(s) == length
    )


@lru_cache
def wordle_answers(length):
    return tuple((DATA / f"wordle-{length}-mystery.txt").read_text().upper().split())


@lru_cache
def dictionary(length):
    return frozenset((DATA / f"wordle-{length}-guess.txt").read_text().upper().split())


def seeded(seed, name):
    return Random(sha256(f"boredom/1/{seed}/{name}".encode()).digest())


def neighbors(i, n):
    r, c = divmod(i, n)
    for j, ok in (
        (i - 1, c > 0),
        (i + 1, c < n - 1),
        (i - n, r > 0),
        (i + n, r < n - 1),
    ):
        if ok:
            yield j


def edge(a, b):
    return min(a, b), max(a, b)


def feedback(answer, guess):
    marks = [2 if a == b else 0 for a, b in zip(answer, guess)]
    left = Counter(a for a, m in zip(answer, marks) if not m)
    for i, g in enumerate(guess):
        if not marks[i] and left[g]:
            marks[i] = 1
            left[g] -= 1
    return marks


def lines(n):
    return [list(range(i * n, i * n + n)) for i in range(n)] + [
        list(range(i, n * n, n)) for i in range(n)
    ]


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


def binary_search(board, links, rng=None):
    n = isqrt(len(board))
    rows, masks = binary_masks(n)
    full = (1 << len(rows)) - 1
    domains = [full] * (2 * n)
    for i, v in enumerate(board):
        if v:
            r, c = divmod(i, n)
            domains[r] &= masks[c] if v == 1 else ~masks[c]
    for (i, j), eq in links.items():
        r, c = divmod(i, n)
        line, k = (r, c) if j == i + 1 else (n + c, r)
        diff = masks[k] ^ masks[k + 1]
        domains[line] &= ~diff if eq else diff

    def search(d):
        while True:
            old = d[:]
            for i, choices in enumerate(old):
                if not choices:
                    return
                side = i // n
                for j, mask in enumerate(masks):
                    other = (1 - side) * n + j
                    if not choices & mask:
                        d[other] &= ~masks[i % n]
                    elif not choices & ~mask:
                        d[other] &= masks[i % n]
            if old == d:
                break
        options = [(v.bit_count(), i) for i, v in enumerate(d) if v.bit_count() > 1]
        if not options:
            yield tuple(v for line in d[:n] for v in rows[line.bit_length() - 1])
            return
        _, i = min(options)
        bits = [1 << j for j in range(len(rows)) if d[i] >> j & 1]
        if rng:
            rng.shuffle(bits)
        for bit in bits:
            trial = d[:]
            trial[i] = bit
            yield from search(trial)

    yield from search(domains)


@lru_cache
def sudoku_peers(n):
    h = isqrt(n)
    w = n // h
    units = lines(n) + [
        [r * n + c for r in range(i, i + h) for c in range(j, j + w)]
        for i in range(0, n, h)
        for j in range(0, n, w)
    ]
    return [
        sorted(set().union(*(u for u in units if i in u)) - {i}) for i in range(n * n)
    ]


def sudokus(board, rng=None):
    b = list(board)
    n = isqrt(len(b))
    peers = sudoku_peers(n)

    def search():
        pos = -1
        best = None
        for i, v in enumerate(b):
            if v:
                continue
            used = {b[j] for j in peers[i]}
            opts = [x for x in range(1, n + 1) if x not in used]
            if not opts:
                return
            if best is None or len(opts) < len(best):
                pos, best = i, opts
                if len(best) == 1:
                    break
        if pos < 0:
            yield tuple(b)
            return
        if rng:
            rng.shuffle(best)
        for v in best:
            b[pos] = v
            yield from search()
        b[pos] = 0

    yield from search()


def fill_grid(rng, binary, n=6, hard=False):
    if binary:
        return binary_grid(rng, n, hard)
    if hard or n != 6:
        return rated_sudoku(rng, n, hard)
    solution = next(sudokus([0] * 36, rng))
    board = list(solution)
    for i in rng.sample(range(36), 36):
        board[i] = 0
        sols = sudokus(board)
        next(sols)
        if next(sols, None):
            board[i] = solution[i]
        if board.count(0) >= 24:
            break
    return board, solution, {}


def binary_deductions(board, links):
    """Yield only single-line deductions, without branching or reading the answer.

    Every remaining pattern on a line must agree on a square before it is
    filled. Additional correct moves only narrow the possible patterns.
    """
    n = isqrt(len(board))
    patterns, masks = binary_masks(n)
    units = lines(n)
    possible = [(1 << len(patterns)) - 1] * (2 * n)
    for (i, j), same in links.items():
        r, c = divmod(i, n)
        line, k = (r, c) if j == i + 1 else (n + c, r)
        diff = masks[k] ^ masks[k + 1]
        possible[line] &= ~diff if same else diff
    work = list(board)
    pending = set(range(2 * n))
    while pending:
        current = sorted(pending)
        pending.clear()
        moves = {}
        for k in current:
            cells = units[k]
            choices = possible[k]
            for j, i in enumerate(cells):
                if work[i]:
                    choices &= masks[j] if work[i] == 1 else ~masks[j]
            if not choices:
                return
            possible[k] = choices
            for j, i in enumerate(cells):
                if work[i]:
                    continue
                if not choices & masks[j]:
                    moves[i] = (2, k)
                elif not choices & ~masks[j]:
                    moves[i] = (1, k)
        if not moves:
            return
        yield moves
        for i, (value, k) in moves.items():
            work[i] = value
            pending.add(n + i % n if k < n else i // n)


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
    for i, (value, k) in moves.items():
        line = lines(n)[k]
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


def binary_grid(rng, n, hard):
    edges = [(i, j) for i in range(n * n) for j in neighbors(i, n) if i < j]
    best = None
    for _ in range(4 if hard else 1):
        solution = next(binary_search([0] * (n * n), {}, rng))
        board = list(solution)
        links = {
            (i, j): solution[i] == solution[j]
            for i, j in rng.sample(edges, n * n // 4 + 1)
        }
        for i in rng.sample(range(n * n), n * n):
            board[i] = 0
            if not deduction_rating(board, links):
                board[i] = solution[i]
            if not hard and board.count(0) >= (30 if n == 6 else int(n * n * 0.68)):
                break
        if hard:
            for edge_key in list(links):
                eq = links.pop(edge_key)
                if not deduction_rating(board, links):
                    links[edge_key] = eq
        score = deduction_rating(board, links)
        if best is None or score > best[0]:
            best = score, (board, solution, links)
    return best[1]


def deduction_rating(board, links):
    left = board.count(0)
    rounds = 0
    for moves in binary_deductions(board, links):
        left -= len(moves)
        rounds += 1
    if left:
        return 0
    return rounds * 3 + board.count(0) - len(links) + len(board)


@lru_cache
def rosters(n):
    return [
        tuple(r * n + c for r, c in enumerate(p))
        for p in permutations(range(n))
        if all(abs(a - b) > 1 for a, b in pairwise(p))
    ]


@lru_cache
def roster_masks(n):
    masks = [0] * (n * n)
    for k, placement in enumerate(rosters(n)):
        for cell in placement:
            masks[cell] |= 1 << k
    return masks


def crowns(rng, n=7):
    # Grow connected territories from a legal placement. Reject ambiguous maps.
    candidates = rosters(n)
    while True:
        answer = rng.choice(candidates)
        regions = [-1] * (n * n)
        for k, i in enumerate(answer):
            regions[i] = k
        frontier = [(j, regions[i]) for i in answer for j in neighbors(i, n)]
        while frontier:
            k = rng.randrange(len(frontier))
            i, v = frontier[k]
            frontier[k] = frontier[-1]
            frontier.pop()
            if regions[i] < 0:
                regions[i] = v
                frontier.extend((j, v) for j in neighbors(i, n) if regions[j] < 0)
        # A placement uses every region once iff it touches all n regions.
        masks = roster_masks(n)
        covers = [0] * n
        for i, region in enumerate(regions):
            covers[region] |= masks[i]
        remaining = covers[0]
        for covered in covers[1:]:
            remaining &= covered
        if remaining.bit_count() == 1:
            return regions, answer


def weave(rng, n):
    # Backbite moves randomize a serpentine path without losing any square.
    path = [
        r * n + (c if r % 2 == 0 else n - 1 - c) for r in range(n) for c in range(n)
    ]
    for _ in range(n * n * 4):
        if rng.randrange(2):
            path.reverse()
        j = rng.choice(list(neighbors(path[-1], n)))
        k = path.index(j) + 1
        path[k:] = reversed(path[k:])
    return path


def turns(path):
    return sum(b - a != c - b for a, b, c in zip(path, path[1:], path[2:]))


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
    spare = [
        (i, j)
        for i in range(n * n)
        for j in neighbors(i, n)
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


def patches(rng, n=6):
    remaining = set(range(n * n))
    pieces = []
    while remaining:
        a = min(remaining)
        possible = [
            rectangle(a, b, n)
            for b in sorted(remaining)
            if b % n >= a % n
            and 2 <= len(rectangle(a, b, n)) <= 6
            and rectangle(a, b, n) <= remaining
        ]
        piece = rng.choice(possible) if possible else frozenset([a])
        remaining.difference_update(piece)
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
    while True:
        tiles = [0] * (n * n)
        tiles[rng.randrange(n * n)] = 2 ** (n + 3)
        moves = []
        for _ in range(target):
            opts = [
                (i, j)
                for i, v in enumerate(tiles)
                if v >= 2
                for j in neighbors(i, n)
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


def categories(rng):
    rows = (DATA / "categories.txt").read_text().strip().splitlines()
    names, examples = rng.choice(rows).split(":")
    return names.upper().split("|"), rng.sample(examples.split(","), 5)


def ladder(rng, n=7):
    clues = dict(
        s.split(":", 1) for s in (DATA / "clues.txt").read_text().upper().splitlines()
    )
    adjacent = {
        a: [b for b in clues if sum(x != y for x, y in zip(a, b)) == 1] for a in clues
    }

    def extend(path):
        if len(path) == n:
            return path
        opts = adjacent[path[-1]][:]
        rng.shuffle(opts)
        for b in opts:
            if b not in path and not any(b in adjacent[a] for a in path[:-1]):
                found = extend(path + [b])
                if found:
                    return found

    for a in rng.sample(list(clues), len(clues)):
        words = extend([a])
        if words:
            return [(w, clues[w].capitalize()) for w in words]
    raise ValueError("No ladder in dictionary")


def sudoku_score(board, n):
    # Fewer simultaneous singles leave longer chains of dependent moves.
    peers = sudoku_peers(n)
    work = list(board)
    rounds = 0
    while 0 in work:
        forced = []
        for i, v in enumerate(work):
            if not v:
                possible = set(range(1, n + 1)) - {work[j] for j in peers[i]}
                if len(possible) == 1:
                    forced.append((i, possible.pop()))
        if not forced:
            return rounds + 2 * work.count(0)
        rounds += 1
        for i, v in forced:
            work[i] = v
    return rounds


def rated_sudoku(rng, n, hard):
    best = None
    for _ in range((4 if n <= 6 else 2) if hard else 1):
        solution = next(sudokus([0] * (n * n), rng))
        board = list(solution)
        for i in rng.sample(range(n * n), n * n):
            board[i] = 0
            sols = sudokus(board)
            next(sols)
            if next(sols, None):
                board[i] = solution[i]
            if not hard and board.count(0) >= int(n * n * 0.55):
                break
        score = sudoku_score(board, n) + board.count(0)
        if best is None or score > best[0]:
            best = score, (board, solution, {})
    return best[1]


def crown_score(regions, answer):
    # Measure how much remains once obvious single placements are exhausted.
    n = len(answer)
    open_cells = set(range(n * n))
    for turn in range(n):
        forced = None
        for q in answer:
            if q not in open_cells:
                continue
            if any(
                len({i for i in open_cells if unit(i) == unit(q)}) == 1
                for unit in (lambda i: i // n, lambda i: i % n, lambda i: regions[i])
            ):
                forced = q
                break
        if forced is None:
            break
        q = forced
        open_cells = {
            i
            for i in open_cells
            if i // n != q // n
            and i % n != q % n
            and regions[i] != regions[q]
            and max(abs(i // n - q // n), abs(i % n - q % n)) > 1
        }
    return len(open_cells), min(Counter(regions).values())


def rated_crowns(rng, n, hard):
    if not hard:
        return crowns(rng, n)
    return max(
        (crowns(rng, n) for _ in range(6 if n <= 7 else 3)),
        key=lambda x: crown_score(*x),
    )


def patch_choices(labels, n):
    groups = []
    for i, (area, mark) in labels.items():
        options = []
        for w in range(1, n + 1):
            if area % w:
                continue
            h = area // w
            for r in range(max(0, i // n - h + 1), min(i // n, n - h) + 1):
                for c in range(max(0, i % n - w + 1), min(i % n, n - w) + 1):
                    box = rectangle(r * n + c, (r + h - 1) * n + c + w - 1, n)
                    if len(box.intersection(labels)) == 1 and (
                        not mark or shape(box, n) == mark
                    ):
                        options.append(box)
        groups.append(options)
    return groups


def patch_solutions(groups):
    if not groups:
        yield []
        return
    k = min(range(len(groups)), key=lambda i: len(groups[i]))
    for box in groups[k]:
        remaining = [
            [b for b in opts if not b & box] for j, opts in enumerate(groups) if j != k
        ]
        for solution in patch_solutions(remaining):
            yield [box] + solution


def hard_patches(rng, n):
    # Hide shape cues only when the remaining clues still force a unique cover.
    best = None
    for _ in range(6):
        labels, pieces = patches(rng, n)

        def unique(labels=labels):
            choices = patch_choices(labels, n)
            solutions = patch_solutions(choices)
            return next(solutions, None) and not next(solutions, None)

        if not unique():
            continue
        for i, (area, shape_hint) in list(labels.items()):
            labels[i] = (area, "")
            if not unique():
                labels[i] = (area, shape_hint)
        score = sum(len(group) - 1 for group in patch_choices(labels, n))
        if best is None or score > best[0]:
            best = score, (labels, pieces)
    return best[1] if best else hard_patches(rng, n)
