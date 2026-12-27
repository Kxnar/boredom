"""Reproducible puzzle generator benchmark and golden-seed equivalence harness.

Measures steady-state per-puzzle generation latency (ms/puzzle) after warmup,
compares baseline vs candidate runs, and verifies bit-for-bit seed
compatibility via canonical SHA-256 state hashes across every
``(game, size, difficulty)`` mode.
"""

from __future__ import annotations

import argparse
import gc
import hashlib
import json
import math
import platform
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from boredom.games import Game
from boredom.settings import LEVELS, SIZES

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

# Benchmark matrix: (game, size, difficulty, batch_size)
# batch_size is tuned so fast generators amortize timer overhead while slow
# hot-spot generators stay tractable across 5 measured repetitions.
BENCH_CASES: tuple[tuple[str, int, str, int], ...] = (
    ("crowns", 7, "Easy", 10),
    ("crowns", 7, "Hard", 4),
    ("crowns", 8, "Easy", 3),
    ("crowns", 8, "Hard", 2),
    ("sudoku", 6, "Easy", 20),
    ("sudoku", 6, "Hard", 8),
    ("sudoku", 9, "Easy", 3),
    ("sudoku", 9, "Hard", 2),
    ("binary", 6, "Easy", 20),
    ("binary", 6, "Hard", 10),
    ("binary", 8, "Easy", 10),
    ("binary", 8, "Hard", 5),
    ("binary", 10, "Easy", 5),
    ("binary", 10, "Hard", 2),
    ("patches", 6, "Easy", 40),
    ("patches", 6, "Hard", 10),
    ("patches", 8, "Easy", 30),
    ("patches", 8, "Hard", 4),
    ("circuit", 6, "Easy", 40),
    ("circuit", 6, "Hard", 15),
    ("circuit", 8, "Easy", 25),
    ("circuit", 8, "Hard", 10),
    ("fusion", 4, "Easy", 50),
    ("fusion", 4, "Hard", 30),
    ("fusion", 5, "Easy", 25),
    ("fusion", 5, "Hard", 15),
    ("trails", 5, "Easy", 40),
    ("trails", 5, "Hard", 15),
    ("trails", 6, "Easy", 30),
    ("trails", 6, "Hard", 10),
    ("ladder", 5, "Easy", 25),
    ("ladder", 5, "Hard", 25),
    ("ladder", 7, "Easy", 20),
    ("ladder", 7, "Hard", 20),
    ("ladder", 9, "Easy", 15),
    ("ladder", 9, "Hard", 15),
    ("five", 5, "Easy", 100),
    ("five", 5, "Hard", 100),
    ("link", 5, "Easy", 100),
    ("link", 5, "Hard", 100),
)

STATE_FIELDS = (
    "attempts",
    "board",
    "fixed",
    "pos",
    "path",
    "solution",
    "links",
    "regions",
    "labels",
    "walls",
    "words",
    "answer",
    "rungs",
    "order",
    "names",
    "examples",
)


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


def _canonicalize_value(field: str, val):
    if field == "links":
        return [[int(a), int(b), bool(eq)] for (a, b), eq in sorted(val.items())]
    if field == "walls":
        return [[int(a), int(b)] for a, b in sorted(val)]
    if field == "labels":
        out = []
        for k, v in sorted(val.items()):
            if isinstance(v, (tuple, list)):
                out.append([int(k), list(v)])
            else:
                out.append([int(k), v])
        return out
    if field == "solution":
        if isinstance(val, (list, tuple)) and val and isinstance(val[0], (set, frozenset)):
            return [sorted(int(x) for x in piece) for piece in val]
        if isinstance(val, (list, tuple)) and val and isinstance(val[0], (list, tuple)):
            return [list(item) for item in val]
        return list(val)
    if field == "rungs":
        return [[str(w), str(clue)] for w, clue in val]
    if isinstance(val, (set, frozenset)):
        return sorted(val)
    if isinstance(val, (list, tuple)):
        return list(val)
    return val


def canonical_state(g: Game) -> dict:
    """Extract canonical, hash-seed-independent generated puzzle state."""
    state: dict = {
        "kind": g.kind,
        "size": g.n,
        "hard": g.hard,
        "seed": g.seed,
    }
    for field in STATE_FIELDS:
        if hasattr(g, field):
            state[field] = _canonicalize_value(field, getattr(g, field))
    return state


def state_sha256(g: Game) -> str:
    payload = json.dumps(
        canonical_state(g),
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def generate_golden(seeds_per_mode: int = 5) -> dict:
    """Build golden SHA-256 table for every (game, size, difficulty) combination."""
    if seeds_per_mode < 1:
        raise ValueError("seeds_per_mode must be >= 1")
    entries = []
    for kind in ALL_GAMES:
        for size in SIZES[kind]:
            for level in LEVELS:
                hashes = {}
                for idx in range(seeds_per_mode):
                    seed = f"golden-{idx}"
                    g = Game(kind, seed, {"size": size, "difficulty": level})
                    hashes[seed] = state_sha256(g)
                entries.append(
                    {
                        "game": kind,
                        "size": size,
                        "difficulty": level,
                        "hashes": hashes,
                    }
                )
    return {
        "meta": {
            "python": platform.python_version(),
            "platform": platform.platform(),
            "seeds_per_mode": seeds_per_mode,
            "total_modes": len(entries),
            "total_puzzles": sum(len(e["hashes"]) for e in entries),
        },
        "entries": entries,
    }


def verify_golden(golden_data: dict) -> tuple[int, list[dict]]:
    """Verify live generator output against a saved golden SHA-256 snapshot."""
    entries = golden_data.get("entries")
    if not isinstance(entries, list) or not entries:
        raise ValueError("golden file contains no entries")
    expected_modes = {
        (kind, size, level)
        for kind in ALL_GAMES
        for size in SIZES[kind]
        for level in LEVELS
    }
    seen_modes = set()
    checked = 0
    mismatches = []
    for entry in entries:
        kind = entry["game"]
        size = entry["size"]
        level = entry["difficulty"]
        hashes = entry.get("hashes")
        if not isinstance(hashes, dict) or not hashes:
            raise ValueError(f"golden mode {(kind, size, level)} has no seed hashes")
        mode = (kind, size, level)
        if mode not in expected_modes or mode in seen_modes:
            raise ValueError(f"unexpected or duplicate golden mode {mode}")
        seen_modes.add(mode)
        for seed, expected_hash in hashes.items():
            g = Game(kind, seed, {"size": size, "difficulty": level})
            actual_hash = state_sha256(g)
            checked += 1
            if actual_hash != expected_hash:
                mismatches.append(
                    {
                        "game": kind,
                        "size": size,
                        "difficulty": level,
                        "seed": seed,
                        "expected": expected_hash,
                        "actual": actual_hash,
                    }
                )
    missing = expected_modes - seen_modes
    if missing:
        raise ValueError(f"golden file is missing {len(missing)} modes")
    return checked, mismatches


def run_benchmarks(runs: int = 5, games_filter: set[str] | None = None) -> dict:
    """Run steady-state generator benchmarks after warmup."""
    if runs < 1:
        raise ValueError("runs must be >= 1")
    t_all = time.perf_counter()
    results = []

    for kind, size, level, batch in BENCH_CASES:
        if games_filter and kind not in games_filter:
            continue
        opts = {"size": size, "difficulty": level}
        seeds = [f"bench-{i}" for i in range(batch)]

        # Warmup: populate lru_caches and JIT/interpreter paths outside timing.
        Game(kind, "bench-warmup", opts)

        per_puzzle_ms: list[float] = []
        for _ in range(runs):
            gc.collect()
            t0 = time.perf_counter()
            for seed in seeds:
                Game(kind, seed, opts)
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            per_puzzle_ms.append(elapsed_ms / batch)

        s = sorted(per_puzzle_ms)
        p25 = _percentile(s, 0.25)
        p75 = _percentile(s, 0.75)
        results.append(
            {
                "game": kind,
                "size": size,
                "difficulty": level,
                "batch_size": batch,
                "runs": runs,
                "samples_ms": [round(x, 4) for x in per_puzzle_ms],
                "median_ms": round(statistics.median(s), 4),
                "p25_ms": round(p25, 4),
                "p75_ms": round(p75, 4),
                "iqr_ms": round(p75 - p25, 4),
                "min_ms": round(s[0], 4),
                "max_ms": round(s[-1], 4),
                "mean_ms": round(sum(s) / len(s), 4),
            }
        )

    return {
        "meta": {
            "python": platform.python_version(),
            "platform": platform.platform(),
            "runs": runs,
            "total_elapsed_s": round(time.perf_counter() - t_all, 3),
        },
        "results": results,
    }


def format_bench_table(data: dict) -> str:
    lines = [
        "| Game | Size | Diff | Batch | Median (ms) | IQR p25–p75 (ms) | Min (ms) | Max (ms) |",
        "| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for r in data["results"]:
        lines.append(
            f"| {r['game']} | {r['size']} | {r['difficulty']} | {r['batch_size']} "
            f"| {r['median_ms']:.3f} | {r['p25_ms']:.3f}–{r['p75_ms']:.3f} "
            f"| {r['min_ms']:.3f} | {r['max_ms']:.3f} |"
        )
    lines.append("")
    lines.append(
        f"Runs: {data['meta']['runs']} (after warmup) | "
        f"Python {data['meta']['python']} | "
        f"Total elapsed: {data['meta']['total_elapsed_s']:.2f}s"
    )
    return "\n".join(lines)


def format_compare_table(baseline: dict, candidate: dict) -> str:
    cand_map = {
        (r["game"], r["size"], r["difficulty"]): r for r in candidate["results"]
    }
    lines = [
        "| Game | Size | Diff | Baseline Median (ms) | Candidate Median (ms) | Speedup | Delta |",
        "| --- | ---: | --- | ---: | ---: | ---: | ---: |",
    ]
    for b in baseline["results"]:
        key = (b["game"], b["size"], b["difficulty"])
        c = cand_map.get(key)
        if not c:
            continue
        b_med = b["median_ms"]
        c_med = c["median_ms"]
        speedup = (b_med / c_med) if c_med > 0 else float("inf")
        delta_pct = ((c_med - b_med) / b_med * 100.0) if b_med > 0 else 0.0
        lines.append(
            f"| {b['game']} | {b['size']} | {b['difficulty']} "
            f"| {b_med:.3f} | {c_med:.3f} | {speedup:.2f}x | {delta_pct:+.1f}% |"
        )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Reproducible puzzle generator benchmark and golden-seed harness."
    )
    parser.add_argument(
        "--runs",
        type=int,
        default=5,
        help="Measured repetitions per case after warmup (default: 5).",
    )
    parser.add_argument(
        "--games",
        type=str,
        default=None,
        help="Comma-separated subset of games to benchmark.",
    )
    parser.add_argument(
        "--json",
        dest="json_path",
        type=Path,
        default=None,
        help="Write benchmark JSON report to this path.",
    )
    parser.add_argument(
        "--save-golden",
        type=Path,
        default=None,
        help="Generate and save canonical golden-seed SHA-256 table to this path.",
    )
    parser.add_argument(
        "--verify-golden",
        type=Path,
        default=None,
        help="Verify current generators against a saved golden-seed SHA-256 table.",
    )
    parser.add_argument(
        "--golden-seeds",
        type=int,
        default=5,
        help="Fixed seeds per (game, size, difficulty) for --save-golden (default: 5).",
    )
    parser.add_argument(
        "--compare",
        nargs=2,
        metavar=("BASELINE_JSON", "CANDIDATE_JSON"),
        type=Path,
        default=None,
        help="Compare two benchmark JSON files and print speedup table.",
    )
    args = parser.parse_args(argv)

    if args.compare is not None:
        base_data = json.loads(args.compare[0].read_text())
        cand_data = json.loads(args.compare[1].read_text())
        print(format_compare_table(base_data, cand_data))
        return 0

    if args.runs < 1:
        parser.error("--runs must be >= 1")
    if args.golden_seeds < 1:
        parser.error("--golden-seeds must be >= 1")
    paths = [p for p in (args.save_golden, args.verify_golden, args.json_path) if p]
    for i, path in enumerate(paths):
        for other in paths[:i]:
            if path.resolve() == other.resolve() or (
                path.exists() and other.exists() and path.samefile(other)
            ):
                parser.error("golden input, golden output and benchmark JSON must be distinct")

    if args.save_golden is not None:
        t0 = time.perf_counter()
        golden = generate_golden(seeds_per_mode=args.golden_seeds)
        args.save_golden.parent.mkdir(parents=True, exist_ok=True)
        args.save_golden.write_text(json.dumps(golden, indent=2) + "\n")
        print(
            f"Saved {golden['meta']['total_puzzles']} golden hashes across "
            f"{golden['meta']['total_modes']} modes to {args.save_golden} "
            f"in {time.perf_counter() - t0:.2f}s"
        )
        if args.verify_golden is None and args.json_path is None:
            return 0

    if args.verify_golden is not None:
        t0 = time.perf_counter()
        golden_data = json.loads(args.verify_golden.read_text())
        checked, mismatches = verify_golden(golden_data)
        if mismatches:
            print(
                f"GOLDEN MISMATCH: {len(mismatches)}/{checked} puzzles differed!",
                file=sys.stderr,
            )
            for m in mismatches[:10]:
                print(f"  {m}", file=sys.stderr)
            return 1
        print(
            f"Golden verification PASSED: {checked}/{checked} puzzles matched "
            f"bit-for-bit in {time.perf_counter() - t0:.2f}s"
        )
        if args.json_path is None:
            return 0

    games_filter = (
        {g.strip() for g in args.games.split(",") if g.strip()}
        if args.games
        else None
    )
    data = run_benchmarks(runs=args.runs, games_filter=games_filter)
    print(format_bench_table(data))
    if args.json_path is not None:
        args.json_path.parent.mkdir(parents=True, exist_ok=True)
        args.json_path.write_text(json.dumps(data, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
