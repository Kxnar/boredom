# boredom

Seven daily puzzles for your terminal. Play offline, share a seed with a friend, or host your own ranked SSH arcade.

![A terminal session playing Binairo+, Crowns and Five](previews/demo.gif)

## Play

On Linux you’ll need Git and Python 3.11 or newer. Installation downloads and verifies the word lists.

```sh
git clone https://github.com/Kxnar/boredom.git
cd boredom
./install.sh
~/.local/bin/boredom --daily
```

Pick a game with the arrow keys and Enter. Press `?` for the rules or Esc to go back.

To play the same board as a friend, both run `~/.local/bin/boredom crowns --seed river-17`.

The Go SSH server shares a daily seed so everyone gets the same boards, and independent solvers check the generated puzzles.

After installation, run `python3 verify_puzzles.py --quick` from the repository to check a sample.

[Host a local SSH arcade](deploy/README.md#local) · [Set up Discord](deploy/README.md#discord) · [Puzzle checks](docs/PUZZLE_VERIFICATION.md) · [Benchmarks](docs/BENCHMARKS.md) · [Security](docs/SECURITY.md) · [Word lists](NOTICE.md)
