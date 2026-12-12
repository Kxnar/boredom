"""Rebuild the local answer pools from pinned upstream word lists."""

from hashlib import sha256
from pathlib import Path
from urllib.request import urlopen

DATA = Path(__file__).resolve().parent / "boredom" / "data"


def build(target, dictionary, source, digest, exclude=()):
    path = DATA / target
    if path.exists():
        if sha256(path.read_bytes()).hexdigest() == digest:
            return
        raise SystemExit(f"Unexpected contents in {path}. Move it aside before retrying.")
    with urlopen("https://raw.githubusercontent.com/" + source, timeout=30) as response:
        words = set(response.read().decode().lower().split())
    words.intersection_update((DATA / dictionary).read_text().split())
    words.difference_update(exclude)
    data = ("\n".join(sorted(words)) + "\n").encode()
    if sha256(data).hexdigest() != digest:
        raise SystemExit(f"Unexpected answer list for {target}. No file written.")
    path.write_bytes(data)
    print(f"Prepared {len(words)} words in {target}")


if __name__ == "__main__":
    build(
        "answers.txt", "dictionary.txt",
        "3b1b/videos/31f8ffe785e860477a6051fde983c02c7d165bc2/_2022/wordle/data/possible_words.txt",
        "89f8d0a7cf608695fc4fd0954b16b4dac7dd5000c9f8b8c8297b06ab8033a01d",
        # These guesses were added after the original seeded pool was fixed.
        "detox geeky inbox latte penne pesto ramen rehab wimpy".split(),
    )
    build(
        "extra_answers.txt", "extra_words.txt",
        "first20hours/google-10000-english/d0736d492489198e4f9d650c7ab4143bc14c1e9e/google-10000-english-usa-no-swears.txt",
        "ccce0dd9f15e8e84fd784fa1b52b11e0a4221f4d9d01747a15d1d809a5e596a9",
    )
