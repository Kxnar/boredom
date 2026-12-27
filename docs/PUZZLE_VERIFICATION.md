# Checking the seeded puzzles

Run `python3 fetch_words.py` first. The verifier reads the pinned word data
directly and uses its own solvers. It covers all ten generators, including
Word Trails, Ladder and Link, which are outside the public menu. It does
not cover recorded archive boards.

```sh
python3 verify_puzzles.py --quick
python3 verify_puzzles.py --seeds 500 --dates 500 --difficulty --json audit.json
python3 verify_puzzles.py --explain patches:6:Easy:verify-40
python3 verify_puzzles.py --difficulty --explain link:3:Hard:2025-01-01
python3 bench/puzzle_compare.py 378f2b4 worktree --count 1200
python3 bench/puzzle_compare.py 378f2b4 worktree --daily --count 1000
python3 bench/puzzle_compare.py 378f2b4 worktree --count 120 --runs 3 --json times.json
```

The full audit checks every size and level against the same 500 named
seeds and 500 consecutive ISO dates starting on 2025-01-01. The comparison
rotates sizes and levels over distinct seeds per game, half dates and half
named seeds. The separate daily run uses default settings and consecutive
dates from 2024-01-01. Both compare all initial fields, including link and clue
order. Timing runs alternate the revisions, warm each mode and record the
latency of each individual game constructor. Maxima are observed samples,
not bounds on future players' waits.

## What can be proved

A test run establishes facts about its inputs. The following invariants
explain why generation preserves solvability and where uniqueness follows
for any returned puzzle. They assume valid game settings and the pinned
data. They do not bound how many retries generation may need.

- **Binairo+** starts with a legal grid. Each deduction agrees with every
  possible completion of a line. If deductions fill the grid, no other
  completion exists. When removing a clue it suffices to deduce that clue
  again. For a removed link it suffices to recover its endpoints. The
  previous deduction sequence then still applies.
- **Sudoku** starts filled and unique. Deleting a clue can only introduce
  a different completion if it changes that cell. Each placement covers
  a cell, row-digit, column-digit and box-digit. The generator forbids the
  deleted value at its cell, then searches for an exact cover of all
  constraints released by the deletions. A column with no choice rules out
  that branch. A singleton must be taken. Otherwise every choice for one
  column is tried until a cover is found or all fail. Thus every accepted
  deletion preserves uniqueness. The independent verifier counts completions
  up to two with a separate implementation of Algorithm X.
- **Crowns** grows each connected region from a different legal crown.
  Enumerating legal column permutations covers every row, column and
  diagonal-touch constraint. Intersecting the sets hitting each region
  retains exactly the legal placements. A valid two-crown swap is enough
  to reject a map early. The verifier searches independently by region.
- **Patchwork** tiles the board first and places one clue per rectangle.
  Easy permits other tilings. Hard starts with a unique cover and hides
  a shape only if no newly permitted rectangle yields a second cover.
  The verifier branches on uncovered cells and checks each retained
  shape for necessity when auditing difficulty.
- **Circuit** preserves a full path by reversing a suffix after connecting
  the endpoint to a neighbour. Checkpoints follow that path and walls
  avoid its edges. **Word Trails** partitions such a path into words.
  Both can have multiple paths.
- **Fusion** records the inverse of every split. The Easy doubler replaces
  the last split's source and restores the same value on the first merge.
  The verifier replays every move under independent merge rules.
- **Ladder** builds an induced one-letter path. Its middle order is unique
  up to reversal. **Five** has one designated target in the guess pool.
  **Link** accepts aliases. Neither word membership nor a stored target
  proves that a player can infer an answer within the guess budget.

Circuit, Trails and Fusion also have bounded searches. A node limit leaves
that search incomplete. The verifier still checks the actual witness. None
of the modes requiring uniqueness relies on a bounded search.

## Difficulty

`--difficulty` checks the documented mechanics. It compares the paired
generator ratings for Binairo+, Sudoku, Crowns and Ladder, and checks turns,
checkpoints and shared letters where applicable. Ties are allowed because
Hard can select the initial candidate. The checks also cover Patchwork cue
removal, Fusion operators and holes, Five guess enforcement and the terminal
hints in Ladder and Link. These are mechanical checks, not measurements
of human difficulty. The JSON report lists failing seeds separately from
the count of valid solutions.

Link displays the same clues and answer length at both levels. Easy
Patchwork accepts any valid tiling. Hard Patchwork requires a unique tiling.
