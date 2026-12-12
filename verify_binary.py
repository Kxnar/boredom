"""Count solutions independently of the generator by indexing all legal grids."""

from functools import lru_cache
from itertools import combinations

from boredom.games import Game


@lru_cache(maxsize=1)
def legal_boards():
    # A row is a six-bit integer. Set bits represent the first symbol.
    rows = {sum(1 << i for i in ones) for ones in combinations(range(6), 3)}
    rows = {r for r in rows if "111" not in f"{r:06b}" and "000" not in f"{r:06b}"}

    def extend(stack):
        if len(stack) == 6:
            columns = {
                sum((r >> c & 1) << i for i, r in enumerate(stack)) for c in range(6)
            }
            if columns <= rows:
                yield sum(r << (6 * i) for i, r in enumerate(stack))
            return
        for r in sorted(rows):
            if len(stack) >= 2:
                a, b = stack[-2:]
                if (a & b & r) or (a | b | r) != 63:
                    continue
            yield from extend((*stack, r))

    return tuple(extend(()))


@lru_cache(maxsize=1)
def index():
    grids = legal_boards()
    return tuple(
        sum(1 << k for k, b in enumerate(grids) if b >> i & 1) for i in range(36)
    )


def matches(g):
    masks = index()
    keep = (1 << len(legal_boards())) - 1
    for i, clue in enumerate(g.board):
        if clue:
            keep &= masks[i] if clue == 1 else ~masks[i]
    for (a, b), same in g.links.items():
        different = masks[a] ^ masks[b]
        keep &= ~different if same else different
    return keep


if __name__ == "__main__":
    print(f"{len(legal_boards())} complete grids before clues", flush=True)
    for seed in ["e002e7a4", *(f"test-{i}" for i in range(1000))]:
        g = Game("binary", seed)
        result = matches(g)
        if seed == "e002e7a4":
            print(f"Screenshot seed: {result.bit_count()} solution(s)", flush=True)
        if result.bit_count() != 1 or legal_boards()[result.bit_length() - 1] != sum(
            1 << i for i, v in enumerate(g.solution) if v == 1
        ):
            raise RuntimeError(f"Verification failed for {seed}")
    print("Verified unique solutions for 1001 seeds")
