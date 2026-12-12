# boredom

Nine offline puzzles share one seed. Run `boredom` for a fresh set. Pick a row with the mouse, press a number or use the arrows and Enter.

Use Python 3.10+ on a Unix-like system. The first install downloads [two word lists](#license-and-word-sources) for personal use. After setup, play offline.

```sh
git clone https://github.com/Kxnar/boredom.git
cd boredom
./install.sh
~/.local/bin/boredom
```

With `~/.local/bin` on your PATH, try these commands.

```sh
boredom
boredom --daily
boredom --seed tea-67
boredom wordle --seed tea-67
boredom queens --hard --size 8
boredom sudoku --size 9 --hard
boredom five --size 6 --attempts 7
boredom --list
```

In Five on seed `tea-67`, try **SLANT** and **PRICE** to see an amber T and a green C.

<img src="previews/crowns.png" alt="Crowns" width="32%"> <img src="previews/circuit.png" alt="Circuit" width="32%"> <img src="previews/sudoku.png" alt="Mini Sudoku" width="32%">

## Share a puzzle

Press **#** to see the command for the current puzzle. From the dashboard this shares the entire set. Click **copy command** or press **Ctrl-S** on the seed screen to copy with Wayland's optional `wl-copy`. You can also select the command with Shift and the mouse. Type another seed there and press Enter to load it. Seeds take 1–24 letters, digits, underscores or hyphens and start with a letter or digit. Case is ignored.

A custom seed ends in a dot and nine characters encoding each game's size, difficulty and guess limit. Share the complete code. Opening a plain seed explicitly restores Easy with the original sizes for that session. Display and assistance preferences stay local. For a specific variant you can combine a seed with flags, e.g. `boredom binary --seed park-7 --hard --size 8`. Without an explicit seed the dashboard uses your saved preferences.

Use the same release for matching boards. Choosing a different theme or playing games in another order leaves the puzzles unchanged. Daily mode uses the local calendar date. Share the printed date seed across time zones.

## Controls

| Key | Action |
| --- | --- |
| 1–9 | Open a game from the dashboard |
| n, d | Fresh set or daily set from the dashboard |
| t or Ctrl-T | Choose a palette and piece set. Use Ctrl-T while typing words. |
| p | Switch rendering between Text and Pixel art in every game |
| i | Show a hint for the current position without playing it |
| ? | Show rules and shortcuts |
| Esc or q | Return to the dashboard, or confirm quitting from there |
| Backtick | Open settings or apply changes and resume |
| Shift-I / Shift-P / Shift-Q | While entering words, use uppercase I for hints, P for style and Q for home. Lowercase letters type normally. |
| c | Check for conflicts in Sudoku, Binairo+ and Crowns |
| m | Toggle Sudoku pencil marks |
| Arrows or h j k l | Move on the grid |
| Space or Enter | Select a tile |
| Hold Space or a digit + arrows / h j k l | Paint while moving in Crowns, Binairo+ and Sudoku |
| Hold 0 or Backspace + movement | Erase along a path |
| Hold Space + movement in Word Trails | Trace letters until the word completes |
| Backspace | Clear, cancel or trim a path |
| u or Ctrl-Z | Undo a grid move. Hold to undo multiple moves in Circuit |
| Ctrl-R | Restart the current puzzle |
| Ctrl-N | Replace the set with a new seed |
| Ctrl-C | Quit immediately |

In a terminal that reports key releases, like Foot, Space cycles once and paints the resulting mark until released. Digits choose the mark directly. In Crowns, hold **1** to cross out a row. In Sudoku, painting also works with pencil marks. Fixed clues stay untouched. **u** undoes a whole stroke. Use **Hold keys to paint** and **Paint empty cells only** in settings to change this behaviour. Terminals without release events still support taps and mouse dragging.

## Hints

Press **i** or click **i hint** for a two-line prompt about the current position. The first line points out a pattern. The second asks what you can deduce from it. The cursor, entries, guesses and undo history stay put. While typing words, press **Shift-I** for a hint. A warning appears when the keyboard or terminal reports Caps Lock is on.

For example, two rows in Crowns might each be limited to the same two columns. The hint asks what that means for other rows. In Five, hints use only the feedback already shown. If a position cannot be completed, look for a prompt to recheck the constraints or backtrack.

## Customizing a game

**Backtick** opens settings for the current game. Use ↑ ↓ to select and ← → to change, or click a row. **Backtick** applies and resumes. Changing puzzle parameters after a move asks before replacing that board. **d** discards edits, **x** restores defaults and Esc or q applies and returns to the dashboard. Asterisks mark unsaved edits.

General style sets Text or Pixel art across boards. Choose Rendering inside a game to override it. Crowns and Binairo+ also offer individual piece sets. Larger tiles and pixel art need enough space for the selected board. Compact windows fall back to text. For the original 6 × 6 Binairo+ the threshold is 59 × 30.

The optional personal timer pauses while menus are open. Sudoku starts with live conflict warnings off. Press **c** for an on-demand conflict check. It checks the current rules, so a conflict-free partial board may still lead to a dead end. Turn off validation on completion to require a manual check before a win. Crowns can label regions and mark attacked cells. Binairo+ has separate toggles for triples, balance and comparisons.

Settings are saved per game in `$XDG_CONFIG_HOME/boredom/games.json` and the general palette, style and symbols in `$XDG_CONFIG_HOME/boredom/theme.json`. The default config directory is `~/.config`. Progress lasts until quitting or changing seed. No account or network connection is required.

## Games

These are original puzzles with independent boards and clues. The aliases below are accepted by the command line.

| Key | Game | Alias | How to play |
| --- | --- | --- | --- |
| 1 | Binairo+ | tango | Balance symbols, avoid triples and respect the comparison marks. Duplicate rows and columns are allowed. Dots mark fixed clues. |
| 2 | Crowns | queens | Place one crown per row, column and colour. Right-click places a crown. |
| 3 | Circuit | zip | Draw a continuous route through the numbers, covering all tiles. |
| 4 | Patchwork | patches | Drag rectangles or choose opposite corners. Click twice for a single square. |
| 5 | Mini Sudoku | minisudoku | Fill each row, column and 2 × 3 box with 1–6. |
| 6 | Fusion | sumbreak | Drag equal neighbours together until a single tile remains. |
| 7 | Word Trails | wend | Connect letters to find five words covering the entire grid. |
| 8 | Ladder | crossclimb | Solve clues, swap rows to change one letter at a time, then solve both ends. |
| 9 | Five | wordle | Guess a five-letter word in six tries. Brackets show a correct letter in the wrong spot. |

Ladder generates chains from 169 clues. Five and Word Trails draw from 2,300 five-letter words in the intersection of [dwyl's English dictionary](https://github.com/dwyl/english-words) and [3Blue1Brown's possible-answer research list](https://github.com/3b1b/videos/blob/master/_2022/wordle/data/possible_words.txt). Five accepts a broader 15,932-word dictionary based on dwyl plus a few common omissions. The original five-letter pool stays unchanged. Optional four- and six-letter modes use common words from [Google 10,000 English](https://github.com/first20hours/google-10000-english) filtered against dwyl, with the corresponding dwyl entries accepted as guesses.

## Easy and Hard

Easy keeps the original defaults. Select Hard independently or launch `boredom --hard` for a whole set. Bold numbers are the default sizes. The ratings are heuristics, so solve times can overlap.

| Game | Sizes | What Hard changes |
|---|---|---|
| Binairo+ | 4, **6**, 8, 10 | Prune givens and comparisons, then favour puzzles requiring more rounds of forced deductions. |
| Crowns | 5, 6, **7**, 8 | Compare unique region maps and prefer those with more possibilities after forced placements. |
| Circuit | 4, 5, **6**, 7, 8 | Prefer routes with more turns. Give fewer checkpoints and walls to guide the route. |
| Patchwork | 4, 5, **6**, 7, 8 | Remove shape restrictions while preserving a unique tiling. Bare numbers constrain only the area. |
| Mini Sudoku | 4, **6**, 9 | Remove redundant clues and rank by rounds of forced singles and unresolved cells. |
| Fusion | 3, **4**, 5 | Fill the board and remove the wildcard. All start positions reverse a winning sequence. |
| Word Trails | 4, **5**, 6 | Prefer more turns and a smaller set of overlapping letters. |
| Ladder | 5, **7**, 9 rows | Prefer more shuffled chains and mask vowels in the last two clues. |
| Five | 4, **5**, 6 letters and 4–8 guesses | Reuse all revealed letters including repeats and keep correct placements. |

The difficulty measures adapt the idea of [step complexity and dependencies](https://arxiv.org/abs/1403.7373) and [candidate elimination for rectangles](https://puzzleshikaku.com/about/). The settings reflect [Binairo+ size and difficulty controls](https://www.puzzle-binairo.com/binairo-plus-6x6-hard/), [Sudoku notes and error preferences](https://apps.apple.com/us/app/sudoku-com-number-games/id1193508329) and [Queens assistance options](https://queenspuzzlegame.com/how-to-play).

## Install and verify

Use a UTF-8 truecolour terminal of at least 52 × 22 on a Unix-like system with Python 3.10 or newer. The basic interface uses the Python standard library. In a direct Foot session with Pycairo available, grid labels scale with the tiles using Sixel graphics. Small windows, tmux and other terminals use text cells. Patchwork shows the required outline around the number on scaled boards. Compact boards use shape markers instead. Run `./install.sh` to build a standalone Python archive at `~/.local/bin/boredom`. The archive includes the locally fetched answers and is for personal use. To run from source, use `python3 fetch_words.py` once, then `python3 -m boredom`.

```sh
./install.sh
python3 -m unittest
python3 verify_binary.py
python3 smoke.py
```

The installed-command smoke test uses a disposable pseudo-terminal and configuration directory and needs Python 3.11 or newer. The unit suite checks solution playback, selected uniqueness guarantees, repeated-letter scoring, mouse targets and reproducibility.

Binairo+ permits identical lines. The generator removes a clue only when it can still solve every cell by checking legal patterns within individual rows and columns. Press **i** for a pattern to examine without revealing the placement. A correct move can only narrow the remaining patterns. An incorrect entry can leave no valid completion. This rule change regenerates Binairo+ boards for earlier seeds while preserving size and difficulty codes.

The independent verifier enumerates the 11,222 legal completed 6 × 6 grids before filtering them by the clues for 1,001 sample seeds.

## License and word sources

The original code is available under the [MIT License](LICENSE). The third-party word lists have separate terms.

- The bundled guess dictionaries use [dwyl/english-words](https://github.com/dwyl/english-words/blob/master/LICENSE.md), released under the Unlicense.
- The five-letter answers use a filtered selection from [3Blue1Brown’s research list](https://github.com/3b1b/videos/blob/master/_2022/wordle/data/possible_words.txt). The source repository uses [CC BY-NC-SA 4.0](https://github.com/3b1b/videos/blob/master/LICENSE.txt).
- Four- and six-letter answers come from Josh Kaufman’s filtered US English list. Its [data notice](https://github.com/first20hours/google-10000-english/blob/master/LICENSE.md) describes educational and personal research use and cautions against commercial use without additional licensing.
