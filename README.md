# boredom

Seven puzzles for your terminal.

<img src="previews/crowns.png" alt="Crowns" width="32%"> <img src="previews/circuit.png" alt="Circuit" width="32%"> <img src="previews/sudoku.png" alt="Mini Sudoku" width="32%">

## Install and play

```sh
git clone https://github.com/Kxnar/boredom.git
cd boredom
./install.sh
~/.local/bin/boredom
```

## Play over SSH

To try the [daily leaderboard](deploy/README.md) locally, run `npm ci --prefix worker`
and `./deploy/local.sh`. In another terminal, run `ssh -p 2222 localhost`.

You'll need an SSH key. If you don't have one, run `ssh-keygen -t ed25519` first.

In [Discord](deploy/README.md#discord), use `/boredom` for the menu or `/tango` to jump into Binairo+.
