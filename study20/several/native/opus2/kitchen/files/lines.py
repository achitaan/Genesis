"""Reads and writes text files."""

import os

from words import normalize


def read_lines(path: str) -> list[tuple[int, str]]:
    """The normalized lines with their numbers, without empty ones and comments.

    Raises OSError if the file does not exist.
    """
    with open(path, encoding="utf-8") as file:
        text = file.read()
    result: list[tuple[int, str]] = []
    for number, raw_line in enumerate(text.split("\n"), 1):
        line = normalize(raw_line)
        if line and not line.startswith("#"):
            result.append((number, line))
    return result


def write_lines(path: str, lines: list[str]) -> None:
    """Writes the file; missing folders are made."""
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    with open(path, "w", encoding="utf-8") as file:
        file.write("".join([line + "\n" for line in lines]))
