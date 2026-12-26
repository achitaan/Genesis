"""Reading line based input files and writing results."""

import os

from errors import broken


def read_lines(path, optional=False):
    """Return (number, text) of every line that counts, white space tidied."""
    try:
        with open(path, encoding="ascii") as handle:
            raw = handle.read().split("\n")
    except OSError:
        if optional:
            return []
        raise broken(path, 0)
    tidy = ((number, " ".join(line.split())) for number, line in enumerate(raw, 1))
    return [(number, line) for number, line in tidy if line and not line.startswith("#")]


def write_text(path, text):
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    with open(path, "w", encoding="ascii", newline="\n") as handle:
        handle.write(text)
