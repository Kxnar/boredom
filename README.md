# boredom

Seven daily puzzles for your terminal. Play solo, share a seed with a friend, or race for a spot on the SSH leaderboard.

![A terminal session playing Binairo+, Crowns and Five](previews/demo.gif)

## Play

On Linux with Python 3.11 or newer, run the following commands. The installer downloads the word lists on the first run.

```sh
git clone https://github.com/Kxnar/boredom.git
cd boredom
./install.sh
~/.local/bin/boredom --daily
```

Pick a game with the arrow keys and Enter. Press `?` for the rules or Esc to go back.

To play the same board as a friend, both run `~/.local/bin/boredom crowns --seed river-17`.

[Host a local SSH arcade](deploy/README.md#local) · [Set up Discord](deploy/README.md#discord) · [Puzzle checks](docs/PUZZLE_VERIFICATION.md) · [Benchmarks](docs/BENCHMARKS.md) · [Security](docs/SECURITY.md) · [Word lists](NOTICE.md)
