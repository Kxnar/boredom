"""Compare the complete initial Game state and single-puzzle latency across revisions.

Run from the repo root after fetch_words.py. Only use trusted local revisions.
Each revision has its own module globals and caches, with identical word data.
"""

import argparse
import gc
import importlib
import json
import re
import statistics
import subprocess
import sys
import tempfile
from datetime import date, timedelta
from itertools import product
from pathlib import Path
from time import perf_counter_ns

if __package__:
    from .puzzle_bench import ALL_GAMES, LEVELS, ROOT, SIZES, Game
else:
    from puzzle_bench import ALL_GAMES, LEVELS, ROOT, SIZES, Game


def load_game(ref, temp, index):
    if ref == "worktree":
        return Game
    # Revisions share the active package's data. The installer used to keep
    # the same checksums inline before they moved into the runtime package.
    subprocess.run(
        ["git", "diff", "--exit-code", ref, "--", "boredom/data"],
        cwd=ROOT, check=True,
    )
    pins = subprocess.check_output(
        ["git", "grep", "-h", "-E", "-o", "[a-f0-9]{64}", ref, "--",
         "fetch_words.py", "boredom/word_pins.py"], cwd=ROOT,
    )
    local = re.findall(rb"[a-f0-9]{64}", (ROOT / "boredom/word_pins.py").read_bytes())
    if sorted(pins.splitlines()) != sorted(local):
        raise ValueError(f"word lists differ at {ref}")
    package = f"puzzle_ref_{index}"
    directory = Path(temp) / package
    directory.mkdir()
    for name in ("__init__", "games", "settings", "puzzles"):
        source = subprocess.check_output(
            ["git", "show", f"{ref}:boredom/{name}.py"], cwd=ROOT,
        )
        (directory / f"{name}.py").write_bytes(source)
    sys.path.insert(0, temp)
    try:
        return importlib.import_module(package + ".games").Game
    finally:
        sys.path.pop(0)


def cases(kind, count, daily=False):
    modes = list(product(SIZES[kind], LEVELS))
    for index in range(count):
        if daily:
            yield (date(2024, 1, 1) + timedelta(days=index)).isoformat(), {}
            continue
        size, level = modes[index % len(modes)]
        seed = (
            (date(2025, 1, 1) + timedelta(days=index)).isoformat()
            if index < count // 2 else f"shared-{index - count // 2}"
        )
        yield seed, {"size": size, "difficulty": level}


def compare(games, kind, count, runs, daily=False):
    samples = [[] for _ in games]
    mismatches = []
    if runs:
        for game in games:
            for size, level in product(SIZES[kind], LEVELS):
                game(kind, "warmup", {"size": size, "difficulty": level})
        gc.collect()
    for index, (seed, options) in enumerate(cases(kind, count, daily)):
        expected = None
        for rep in range(runs or 1):
            # Alternate order within each matched seed and between seeds.
            order = list(range(len(games)))
            if (index + rep) % 2:
                order.reverse()
            for i in order:
                game = games[i]
                if runs:
                    start = perf_counter_ns()
                puzzle = game(kind, seed, options)
                if runs:
                    samples[i].append((perf_counter_ns() - start) / 1e6)
                state = vars(puzzle).copy()
                # Dict equality ignores insertion order, which can affect hints.
                for key in ("links", "labels"):
                    if key in state:
                        state[key] = list(state[key].items())
                if expected is None:
                    expected = state
                elif state != expected:
                    fields = [
                        k for k in sorted(state.keys() | expected.keys())
                        if k not in state or k not in expected or state[k] != expected[k]
                    ]
                    mismatches.append({"seed": seed, **options, "fields": fields})
    result = {"count": count, "mismatches": mismatches}
    if runs:
        inputs = list(cases(kind, count, daily))
        result["timings"] = [
            {
                "median_ms": statistics.median(s),
                "max_ms": max(s),
                "worst": inputs[s.index(max(s)) // runs],
                "round_medians_ms": [statistics.median(s[r::runs]) for r in range(runs)],
                "total_ms": sum(s),
                "samples_ms": s,
            }
            for s in samples
        ]
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("refs", nargs="+", help="Local revisions or worktree")
    parser.add_argument("--count", type=int, default=1200, help="Distinct seeds per game")
    parser.add_argument("--daily", action="store_true",
                        help="Use consecutive dates from 2024-01-01 with default game settings")
    parser.add_argument("--runs", type=int, default=0, help="Time this many repetitions per seed")
    parser.add_argument("--games", nargs="+", choices=ALL_GAMES, default=ALL_GAMES)
    parser.add_argument("--json", type=Path)
    args = parser.parse_args()
    if len(args.refs) < 2 or args.count < 1 or args.runs < 0:
        parser.error("use at least two revisions, a positive count and non-negative runs")
    results = {}
    with tempfile.TemporaryDirectory() as temp:
        games = [load_game(ref, temp, i) for i, ref in enumerate(args.refs)]
        for kind in args.games:
            row = results[kind] = compare(games, kind, args.count, args.runs, args.daily)
            print(kind, args.count, "mismatches", len(row["mismatches"]),
                  row["mismatches"][:2], flush=True)
            for ref, t in zip(args.refs, row.get("timings", [])):
                print(f"  {ref} median {t['median_ms']:.5f} max {t['max_ms']:.5f} ms",
                      t["worst"], flush=True)
            if args.json:
                data = {"refs": args.refs, "runs": args.runs, "daily": args.daily, "results": results}
                args.json.write_text(json.dumps(data, indent=2) + "\n")
    return int(any(r["mismatches"] for r in results.values()))


if __name__ == "__main__":
    raise SystemExit(main())
