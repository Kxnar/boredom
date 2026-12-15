"""Rebuild the local word pools from pinned upstream word lists."""

from hashlib import sha256
from pathlib import Path
from urllib.request import urlopen

DATA = Path(__file__).resolve().parent / "boredom" / "data"


BALLPARK = (
    "Ballpark-Figures/wordle/cea129391dc8f31d3386d27362987d78f7e68f50/"
    "math/data/shared/words/"
)
WORDLE_FILES = {
    "4-guess.txt": "5a278befd3d3ec776f06983dd2e2f39edfcaf953bbfba350420562d080c04983",
    "4-mystery.txt": "25dc83550e08fbe75bcdb4ce7c5ad069be6429b9982acdf3697a8656aca75f87",
    "5-guess.txt": "feacc549249b5dcb43e2799fbbcda14ebc33d55904fb15d043779104e60c1579",
    "5-mystery.txt": "f40e47975cf360ff9febe7d49c8e285054d8fa3fb9644cea575922060951d6ee",
    "6-guess.txt": "9c1791cf4db5db004eb3c432e2c75615ee5ccc8c4fff10aaa8da8a11b9227842",
    "6-mystery.txt": "4c22a5845860de2ca195b9efd39cd42894884a0630ca416b587e39ebf026adc6",
}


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
        "89f8d0a7cf608695fc4fd0954b16b4dac7dd5000c9f8b8c8297b06ab8033a01d",
        # These guesses were added after the original seeded pool was fixed.
        "detox geeky inbox latte penne pesto ramen rehab wimpy".split(),
    )
    build(
        "extra_answers.txt", "extra_words.txt",
        "first20hours/google-10000-english/d0736d492489198e4f9d650c7ab4143bc14c1e9e/google-10000-english-usa-no-swears.txt",
        "ccce0dd9f15e8e84fd784fa1b52b11e0a4221f4d9d01747a15d1d809a5e596a9",
    )
