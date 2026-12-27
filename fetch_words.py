"""Rebuild the local word pools from pinned upstream word lists."""

from hashlib import sha256
from pathlib import Path
from urllib.request import urlopen

from boredom.word_pins import ANSWERS, EXTRA_ANSWERS, WORDLE_FILES

DATA = Path(__file__).resolve().parent / "boredom" / "data"


BALLPARK = (
    "Ballpark-Figures/wordle/cea129391dc8f31d3386d27362987d78f7e68f50/"
    "math/data/shared/words/"
)


def build(target, dictionary, source, digest, exclude=()):
    path = DATA / target
    if path.exists():
        if sha256(path.read_bytes()).hexdigest() == digest:
            return
        raise SystemExit(f"Unexpected contents in {path}. Move it aside before retrying.")
    with urlopen("https://raw.githubusercontent.com/" + source, timeout=30) as response:
        data = response.read()
    if dictionary:
        words = set(data.decode().lower().split())
        words.intersection_update((DATA / dictionary).read_text().split())
        words.difference_update(exclude)
        data = ("\n".join(sorted(words)) + "\n").encode()
    if sha256(data).hexdigest() != digest:
        raise SystemExit(f"Unexpected word list for {target}. No file written.")
    path.write_bytes(data)
    print(f"Prepared {len(data.split())} words in {target}")


if __name__ == "__main__":
    for name, digest in WORDLE_FILES.items():
        length, filename = name.split("-")
        folder = "" if length == "5" else f"hello/len{length}/"
        build("wordle-" + name, None, BALLPARK + folder + filename, digest)

    build(
        "answers.txt", "dictionary.txt",
        "3b1b/videos/31f8ffe785e860477a6051fde983c02c7d165bc2/_2022/wordle/data/possible_words.txt",
        ANSWERS,
        # These guesses were added after the original seeded pool was fixed.
        "detox geeky inbox latte penne pesto ramen rehab wimpy".split(),
    )
    build(
        "extra_answers.txt", "extra_words.txt",
        "first20hours/google-10000-english/d0736d492489198e4f9d650c7ab4143bc14c1e9e/google-10000-english-usa-no-swears.txt",
        EXTRA_ANSWERS,
    )
