"""Coaching prompts based on the current position. Never return an action."""

from itertools import combinations
from math import isqrt

from . import puzzles as p
from .puzzles import square


def row(k):
    return str(k + 1)


def col(k):
    return chr(65 + k)


def binary(g):
    n = g.n
    for (i, j), same in g.links.items():
        if bool(g.board[i]) != bool(g.board[j]):
            filled = i if g.board[i] else j
            mark = "=" if same else "×"
            return (
                f"Follow the {mark} beside {square(filled, n)}.",
                "What does it tell you about the blank?",
            )
    moves = next(p.binary_deductions(g.board, g.links), {})
    for k, line in enumerate(p._lines(n)):
        values = [g.board[i] for i in line]
        if not any(i in moves for i in line):
            continue
        name = f"row {row(k)}" if k < n else f"column {col(k - n)}"
        if n // 2 in (values.count(1), values.count(2)):
            return (
                f"Count each symbol in {name}.",
                f"Which has already reached its limit of {n // 2}?",
            )
        for j in range(n - 2):
            triple = values[j : j + 3]
            if 0 in triple and (triple.count(1) == 2 or triple.count(2) == 2):
                return (
                    f"Look at positions {j + 1}–{j + 3} in {name}.",
                    "Which choice would make three in a row?",
                )
    _, k = next(iter(moves.values()))
    name = f"row {row(k)}" if k < n else f"column {col(k - n)}"
    return (
        f"List balanced patterns for {name}.",
        "After triples and links, which spots agree?",
    )


def sudoku(g):
    n = g.n
    peers = p.sudoku_peers(n)
    options = {
        i: set(range(1, n + 1)) - {g.board[j] for j in peers[i]}
        for i, v in enumerate(g.board)
        if not v
    }
    i = min(options, key=lambda k: len(options[k]))
    if len(options[i]) == 1:
        return (
            f"Compare row {row(i // n)} with column {col(i % n)}.",
            "Include the box. Which digit is still missing?",
        )
    _, _, _, _, _, units = p._sudoku_meta(n)
    for k, unit in enumerate(units):
        name = (
            f"row {row(k)}"
            if k < n
            else f"column {col(k - n)}"
            if k < 2 * n
            else f"the box at {square(unit[0], n)}"
        )
        spots = {j: options[j] for j in unit if j in options}
        for digit in range(1, n + 1):
            if sum(digit in choices for choices in spots.values()) == 1:
                return (
                    f"Scan {name} for places to fit a {digit}.",
                    "Which blanks can you rule out for that digit?",
                )
        for a, b in combinations(spots, 2):
            pair = spots[a]
            if (
                len(pair) == 2
                and pair == spots[b]
                and any(pair & spots[j] for j in spots if j not in (a, b))
            ):
                return (
                    f"{square(a, n)} and {square(b, n)} share just two candidates.",
                    f"What does that rule out in {name}?",
                )
    return (
        f"List the {len(options[i])} candidates at {square(i, n)}.",
        "Try each mentally. Which leaves a dead end?",
    )


def crown(g):
    n = g.n
    available = {i for i, v in enumerate(g.board) if not v} - g.attacked()
    if not available:
        return ("Every crown is down.", "Press c to check the board.")
    rows = [{i for i in available if i // n == k} for k in range(n)]
    cols = [{i for i in available if i % n == k} for k in range(n)]
    regions = [{i for i in available if g.regions[i] == k} for k in range(n)]
    axes = (
        ("row", rows, row, "column", col, lambda i: i % n),
        ("column", cols, col, "row", row, lambda i: i // n),
    )
    for axis, groups, label, _, _, _ in axes:
        for k, cells in enumerate(groups):
            if len(cells) == 1:
                return (
                    f"Check the remaining space in {axis} {label(k)}.",
                    "After exclusions and attacks, how many fit?",
                )
    for k, cells in enumerate(regions):
        if len(cells) == 1:
            if g.regions.count(k) == 1:
                return (
                    "Compare the sizes of the unfilled regions.",
                    "Which has no choice about its crown?",
                )
            anchor = next(
                i for i, v in enumerate(g.regions) if v == k and i not in cells
            )
            return (
                f"Scan the region containing {square(anchor, n)}.",
                "How many spaces can still take its crown?",
            )
    # Hall pairs: two rows confined to two columns consume both columns.
    # The transpose gives the same deduction for two columns.
    for axis, groups, label, other, other_label, index in axes:
        for a, b in combinations(range(n), 2):
            if not groups[a] or not groups[b]:
                continue
            pair = {index(i) for i in groups[a] | groups[b]}
            if len(pair) != 2:
                continue
            outside = [
                k
                for k, cells in enumerate(groups)
                if k not in (a, b) and any(index(i) in pair for i in cells)
            ]
            if outside:
                x, y = map(other_label, sorted(pair))
                where = f"{axis} {label(outside[0])}"
                if len(outside) == 2:
                    where = f"{axis}s {label(outside[0])} and {label(outside[1])}"
                return (
                    f"{axis.title()}s {label(a)} and {label(b)} must split {other}s {x} and {y}.",
                    f"What can you rule out in {where}?",
                )
    for k, cells in enumerate(regions):
        if not cells:
            continue
        anchor = square(g.regions.index(k), n)
        for axis, groups, label, _, _, _ in axes:
            for j, group in enumerate(groups):
                if cells < group:
                    return (
                        f"The region at {anchor} needs {axis} {label(j)}.",
                        "What can you exclude outside that region?",
                    )
                if group and group < cells:
                    return (
                        f"{axis.title()} {label(j)} can use just one region.",
                        "What does that rule out in its other cells?",
                    )
        if any(
            all(max(abs(i // n - j // n), abs(i % n - j % n)) <= 1 for j in cells)
            for i in available - cells
        ):
            return (
                f"Compare the choices in the region at {anchor}.",
                "Which outside cells touch every choice?",
            )
    # A pair of regions can also reserve two rows or two columns.
    for a, b in combinations((cells for cells in regions if cells), 2):
        for axis, groups, label, _, _, _ in axes:
            positions = [k for k, group in enumerate(groups) if group & (a | b)]
            if len(positions) == 2 and any(groups[k] - (a | b) for k in positions):
                x, y = map(label, positions)
                return (
                    f"Two regions fit only in {axis}s {x} and {y}.",
                    "Can a third region use either one?",
                )
    candidates = [(len(group), k) for k, group in enumerate(rows) if group]
    count, k = min(candidates)
    return (
        f"Row {row(k)} has {count} possible spots to test.",
        "Which regions lose space under each choice?",
    )


def placement(g):
    # A contradiction can be reported without identifying a hidden piece.
    if g.kind == "crowns":
        if g.errors():
            return (
                "Check the crowns already on the board.",
                "Do any touch or share a row, column or region?",
            )
        if any(v and (v == 2) != (i in g.solution) for i, v in enumerate(g.board)):
            return (
                "Check your exclusions and placed crowns.",
                "Can every region still get a separate row?",
            )
        return crown(g)
    if any(a and a != b for a, b in zip(g.board, g.solution)):
        if g.errors():
            return (
                "Check the filled rows and columns first.",
                "Look for broken rules before adding a mark.",
            )
        return (
            "Check your last deductions. No finish remains.",
            "Undo until each blank has a legal choice.",
        )
    if all(g.board):
        return ("The grid is full.", "Press c to check the board.")
    return sudoku(g) if g.kind == "sudoku" else binary(g)


def patches(g):
    n = g.n
    covered = set().union(*g.pieces)
    labels = {i: v for i, v in g.labels.items() if i not in covered}
    if any(area is None for area, _ in labels.values()):
        return ("Start with a box near an edge.", "Which outlines can fit without covering another clue?")
    groups = [
        [b for b in group if b.isdisjoint(covered)]
        for group in p.patch_choices(labels, n)
    ]
    if not next(p.patch_solutions(groups), None):
        return (
            "A clue has lost all ways to finish.",
            "Which space did the last rectangle take away?",
        )
    if g.pick is not None:
        boxes = {p.rectangle(g.pick, j, n) for j in range(n * n)}
        trial = [
            [box for box in group if g.pick not in box or box in boxes]
            for group in groups
        ]
        if not next(p.patch_solutions(trial), None):
            return (
                "That corner leaves no complete tiling.",
                "Which clue needs space beyond that corner?",
            )
        return (
            "Count the cells along each side of your box.",
            "Which factors of the area fit the gaps?",
        )
    i = min(range(len(groups)), key=lambda j: len(groups[j]))
    clue = list(labels)[i]
    area, _ = labels[clue]
    if len(groups[i]) == 1:
        return (
            f"Look at the area of {area} at {square(clue, n)}.",
            "Which shapes hit an edge or a second clue?",
        )
    for cell in range(n * n):
        if (
            cell not in labels
            and cell not in covered
            and sum(any(cell in b for b in group) for group in groups) == 1
        ):
            return (
                f"Work backwards from the gap at {square(cell, n)}.",
                "Which clues could reach it without overlap?",
            )
    return (
        f"Compare the possible boxes around {square(clue, n)}.",
        "What space do they all need?",
    )


class SearchLimit(Exception):
    pass


def circuit(g):
    # The stored path is a witness only when the current path is its prefix.
    n = g.n
    nn = n * n
    nbrs = p._neighbors_table(n)
    walls = g.walls
    edges_mask = [0] * nn
    for i in range(nn):
        mask = 0
        for j in nbrs[i]:
            if p.edge(i, j) not in walls:
                mask |= 1 << j
        edges_mask[i] = mask
    end = g.solution[-1]
    end_bit = 1 << end
    path_mask = 0
    for i in g.path:
        path_mask |= 1 << i
    left_mask = ((1 << nn) - 1) ^ path_mask
    tip = g.path[-1]
    labels = g.labels
    need = 1 + sum(i in labels for i in g.path)
    if g.path != g.solution[: len(g.path)]:
        seen = set()

        def extend(i, remaining, need):
            if not remaining:
                return True
            if len(seen) > 12000:
                raise SearchLimit
            state = (i, remaining)
            if state in seen:
                return None
            seen.add(state)
            choices = edges_mask[i] & remaining
            # A non-terminal square with just one remaining neighbour
            # needs the current endpoint as its other neighbour.
            m = remaining ^ (remaining & end_bit)
            while m:
                lb = m & -m
                k = lb.bit_length() - 1
                m ^= lb
                if (edges_mask[k] & remaining).bit_count() < 2:
                    choices &= lb
                    if not choices:
                        return None
            opts = []
            cm = choices
            while cm:
                lb = cm & -cm
                j = lb.bit_length() - 1
                cm ^= lb
                opts.append(((edges_mask[j] & remaining).bit_count(), j, lb))
            opts.sort()
            rem_many = bool(remaining & (remaining - 1))
            for _, j, lb in opts:
                if labels.get(j, need) != need or (j == end and rem_many):
                    continue
                if extend(j, remaining ^ lb, need + (j in labels)) is not None:
                    return True
            return None

        if not extend(tip, left_mask, need):
            return (
                "This route cannot finish. Try undo.",
                "Where did the path cut off an exit?",
            )
    legal_count = 0
    rem_many = bool(left_mask & (left_mask - 1))
    cm = edges_mask[tip] & left_mask
    while cm:
        lb = cm & -cm
        j = lb.bit_length() - 1
        cm ^= lb
        if labels.get(j, need) == need and (j != end or not rem_many):
            legal_count += 1
    if legal_count == 1:
        return (
            "Count the exits from the tip of your path.",
            "Which respect the walls and checkpoint order?",
        )
    m = left_mask ^ (left_mask & end_bit)
    while m:
        lb = m & -m
        j = lb.bit_length() - 1
        m ^= lb
        if (edges_mask[j] & left_mask).bit_count() == 1:
            return (
                "Look for a pocket with just one exit.",
                "Can you leave it for later and still get out?",
            )
    m = left_mask & ~edges_mask[tip] & ~end_bit
    while m:
        lb = m & -m
        i = lb.bit_length() - 1
        m ^= lb
        if (edges_mask[i] & left_mask).bit_count() == 2:
            return (
                f"Count the two open sides at {square(i, n)}.",
                "The path must enter and leave. Can either close?",
            )
    return (
        f"Compare the exits towards checkpoint {need}.",
        "Which leaves a way back to the other cells?",
    )


def fusion(g):
    n = g.n
    adjacent = p._neighbors_table(n)
    order = {move: i for i, move in enumerate(g.solution)}
    seen = set()

    def search(board, source=None):
        if len(seen) > 12000:
            raise SearchLimit
        if board in seen:
            return None
        seen.add(board)
        live = {i for i, v in enumerate(board) if v}
        if len(live) == 1:
            return ()
        total = sum(v for v in board if v > 0)
        if not hasattr(g, "day") and -1 not in board and total.bit_count() != 1:
            return None
        # Empty cells never refill, so split components can never meet.
        pending = [min(live)]
        connected = set(pending)
        while pending:
            for j in adjacent[pending.pop()]:
                if j in live and j not in connected:
                    pending.append(j)
                    connected.add(j)
        if live != connected:
            return None
        moves = [
            (i, j)
            for i in sorted(live)
            if source is None or source == i
            for j in adjacent[i]
            if j in live and p.merge_result(board[i], board[j]) is not None
        ]
        for i, j in sorted(moves, key=lambda m: order.get(m, n * n)):
            changed = list(board)
            changed[j] = p.merge_result(board[i], board[j])
            changed[i] = 0
            if search(tuple(changed)) is not None:
                return i, j
        return None

    if not search(tuple(g.board), g.pick):
        if g.pick is not None:
            return (
                "That source leaves no winning sequence.",
                "What changes if the pair merges the other way?",
            )
        return (
            "No winning merges remain. Try undo.",
            "Did the gap split the board or isolate a tile?",
        )
    if g.pick is not None:
        return (
            "The source disappears. The destination stays.",
            "Where could the result find its match?",
        )
    live = [i for i, v in enumerate(g.board) if v]
    if len(live) == 2:
        return ("Only two tiles remain.", "Which rule lets these neighbours combine?")
    if any(v < 0 for v in g.board) and hasattr(g, "day"):
        return ("An operator needs a number next to it.", "Which result could match a nearby tile?")
    if -1 in g.board:
        return (
            "The final value must be a power of two.",
            "How much must the doubler add to the total?",
        )
    if any(sum(bool(g.board[j]) for j in adjacent[i]) == 1 for i in live):
        return (
            "Find a tile with only one neighbour.",
            "What happens if that neighbour disappears?",
        )
    low = min(g.board[i] for i in live)
    return (
        f"Find the smallest tiles, worth {low} each.",
        "Which gaps would strand a doubled tile?",
    )


def trails(g):
    # Equal letters can have multiple paths. Keep a route only if all
    # remaining words still fit without reusing a square.
    n = g.n
    nbrs = p._neighbors_table(n)
    used = set().union(*g.found)

    def routes(word, path):
        if len(path) == n:
            yield path
            return
        for i in nbrs[path[-1]] if path else range(n * n):
            if i not in used and i not in path and g.board[i] == word[len(path)]:
                yield from routes(word, path + [i])

    groups = [list(routes(w, [])) for w in g.words if w not in g.found_words()]

    def cover(groups, blocked):
        if not groups:
            return True
        return any(
            cover(groups[1:], blocked.union(path))
            for path in groups[0]
            if blocked.isdisjoint(path)
        )

    for k, group in enumerate(groups):
        for path in group:
            if path[: len(g.path)] == g.path and cover(
                groups[:k] + groups[k + 1 :], set(path)
            ):
                if g.path:
                    left = n - len(g.path)
                    return (
                        f"Your trace needs {left} more letter"
                        + ("s." if left != 1 else "."),
                        "Which endings leave room for the other words?",
                    )
                if any(
                    sum(j not in used for j in nbrs[i]) == 1
                    for i in range(n * n)
                    if i not in used
                ):
                    return (
                        "Find a letter with only one free neighbour.",
                        "Could it go in the middle of a word?",
                    )
                return (
                    f"Each word uses exactly {n} tiles.",
                    "Which routes would leave a smaller island?",
                )
    if g.path:
        return (
            "The current trace cannot finish the board.",
            "Back up a letter. Can you turn another way?",
        )
    return (
        "These paths leave no full cover. Try undo.",
        "Could a repeated letter use a different tile?",
    )


def ladder(g):
    if g.stage == "sort":
        if g.pick is not None:
            return (
                "Compare the selected word with each other row.",
                "How many differ in exactly one position?",
            )
        return (
            "Count one-letter neighbours for each word.",
            "Which words have only one possible neighbour?",
        )
    if g.stage == "ends":
        if g.hard:
            return (
                "Restore the missing vowels in the clue.",
                "Which nearby word can change by one letter?",
            )
        return (
            "The end word differs from its neighbour once.",
            "Which three positions could stay the same?",
        )
    if g.solved:
        return (
            "Compare the clue with the words you solved.",
            "Can a one-letter change give a synonym?",
        )
    return (
        "Look for the most concrete clue first.",
        "Which four-letter synonyms fit its meaning?",
    )


def five(g):
    # Work only from feedback the player has already seen.
    if not g.guesses:
        return (
            f"Your first guess can test {g.n} distinct letters.",
            "Can you cover vowels and common consonants?",
        )
    feedback = [(word, p.feedback(g.answer, word)) for word in g.guesses]
    for word, marks in feedback:
        if any(
            len({bool(m) for ch, m in zip(word, marks) if ch == c}) > 1 for c in word
        ):
            return (
                "A repeated letter got both colour and grey.",
                "How many copies did that guess account for?",
            )
    green = {j for _, marks in feedback for j, m in enumerate(marks) if m == 2}
    if len(green) == g.n - 1:
        return (
            "Compare the words that fit the green pattern.",
            "Which letters have you already ruled out?",
        )
    if any(m == 1 for _, marks in feedback for m in marks):
        return (
            "Compare misplaced letters across your guesses.",
            "Which positions have they already ruled out?",
        )
    if green:
        return (
            "Keep the green positions as anchors.",
            "Can you test new letters in every other spot?",
        )
    return (
        "All tested letters were absent.",
        "Which unused vowels could carry your next word?",
    )


def suggest(g):
    if g.kind in ("binary", "sudoku", "crowns"):
        return placement(g)
    if g.kind == "link":
        return (
            "Try each clue before and after the same word.",
            "Do any of the phrases share a theme?",
        )
    try:
        return {
            "patches": patches,
            "circuit": circuit,
            "fusion": fusion,
            "trails": trails,
            "ladder": ladder,
            "five": five,
        }[g.kind](g)
    except SearchLimit:
        return (
            "Compare the gaps left by each possible move.",
            "Which would cut off a group of tiles?",
        )
