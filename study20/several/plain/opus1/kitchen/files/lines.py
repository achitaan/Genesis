"""Access to text files, line by line."""

import os

from errors import FileError
from words import squeeze


def read_lines(path):
    """Yields (line number, text) for the lines that are not ignored."""
    try:
        with open(path, "rb") as file:
            text = file.read().decode("utf-8", "surrogateescape")
    except OSError:
        raise FileError(path, 0) from None
    for number, line in enumerate(text.split("\n"), 1):
        line = squeeze(line)
        if line and not line.startswith("#"):
            yield number, line


def write_lines(path, lines):
    """Replaces a file, making missing folders."""
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    text = "".join(line + "\n" for line in lines)
    with open(path, "wb") as file:
        file.write(text.encode("utf-8", "surrogateescape"))
