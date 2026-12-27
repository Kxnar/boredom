"""Checksums shared by the installer and offline release check."""

from hashlib import sha256

WORDLE_FILES = {
    "4-guess.txt": "5a278befd3d3ec776f06983dd2e2f39edfcaf953bbfba350420562d080c04983",
    "4-mystery.txt": "25dc83550e08fbe75bcdb4ce7c5ad069be6429b9982acdf3697a8656aca75f87",
    "5-guess.txt": "feacc549249b5dcb43e2799fbbcda14ebc33d55904fb15d043779104e60c1579",
    "5-mystery.txt": "f40e47975cf360ff9febe7d49c8e285054d8fa3fb9644cea575922060951d6ee",
    "6-guess.txt": "9c1791cf4db5db004eb3c432e2c75615ee5ccc8c4fff10aaa8da8a11b9227842",
    "6-mystery.txt": "4c22a5845860de2ca195b9efd39cd42894884a0630ca416b587e39ebf026adc6",
}
ANSWERS = "89f8d0a7cf608695fc4fd0954b16b4dac7dd5000c9f8b8c8297b06ab8033a01d"
EXTRA_ANSWERS = "ccce0dd9f15e8e84fd784fa1b52b11e0a4221f4d9d01747a15d1d809a5e596a9"


def verify(directory):
    """Check the staged files without network access or changing the slot."""
    required = {"answers.txt": ANSWERS, "extra_answers.txt": EXTRA_ANSWERS}
    required.update(("wordle-" + name, digest) for name, digest in WORDLE_FILES.items())
    for name, expected in required.items():
        if sha256((directory / name).read_bytes()).hexdigest() != expected:
            raise ValueError(f"Unexpected contents in {name}")
