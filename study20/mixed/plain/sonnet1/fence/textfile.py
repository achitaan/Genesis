"""Reading the line oriented files."""

import re

BLANKS = re.compile(r"[ \t]+")


def read_lines(path):
    """The lines of a file; raises OSError or ValueError."""
    with open(path, "rb") as handle:
        text = handle.read().decode("utf-8", "surrogateescape")
    lines = text.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    return [line[:-1] if line.endswith("\r") else line for line in lines]


def numbered_parts(lines):
    """(line number, parts) of every line that is not blank or a comment."""
    for number, line in enumerate(lines, 1):
        parts = [p for p in BLANKS.split(line.split("#", 1)[0]) if p]
        if parts:
            yield number, parts
