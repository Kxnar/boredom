"""Rebuild the local word pools from pinned upstream word lists."""

from hashlib import sha256
from http.client import IncompleteRead
from pathlib import Path
from tempfile import TemporaryDirectory
from time import sleep
from urllib.error import HTTPError
from urllib.request import urlopen

from boredom.word_pins import ANSWERS, EXTRA_ANSWERS, WORDLE_FILES

DATA = Path(__file__).resolve().parent / "boredom" / "data"


BALLPARK = (
    "Ballpark-Figures/wordle/cea129391dc8f31d3386d27362987d78f7e68f50/"
    "math/data/shared/words/"
)


def download(target, source):
    url = "https://raw.githubusercontent.com/" + source
    attempts = 4
    for attempt in range(1, attempts + 1):
        try:
            with urlopen(url, timeout=30) as response:
                return response.read()
        except (OSError, IncompleteRead) as error:
            # HTTPError is an OSError too. Most HTTP failures are permanent.
            if isinstance(error, HTTPError):
                error.close()
                if error.code != 429 and not 500 <= error.code < 600:
                    raise SystemExit(f"Cannot download {target} (HTTP {error.code})") from None
            if attempt == attempts:
                reason = " ".join(str(error).splitlines()) or type(error).__name__
                raise SystemExit(
                    f"Cannot download {target} after {attempts} attempts ({reason})"
                ) from None
            sleep(2 ** (attempt - 1))


def build(target, dictionary, source, digest, exclude=()):
    path = DATA / target
    if path.exists():
        if sha256(path.read_bytes()).hexdigest() == digest:
            return
        raise SystemExit(f"Unexpected contents in {path}. Move it aside before retrying.")
    data = download(target, source)
    if dictionary:
        try:
            words = set(data.decode().lower().split())
        except UnicodeDecodeError:
            raise SystemExit(f"Unexpected word list for {target}. No file written.") from None
        words.intersection_update((DATA / dictionary).read_text().split())
        words.difference_update(exclude)
        data = ("\n".join(sorted(words)) + "\n").encode()
    if sha256(data).hexdigest() != digest:
        raise SystemExit(f"Unexpected word list for {target}. No file written.")
    # Publish only a complete, verified file on the same filesystem.
    with TemporaryDirectory(dir=DATA, prefix=".words-") as tmp:
        staged = Path(tmp) / target
        staged.write_bytes(data)
        staged.replace(path)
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
