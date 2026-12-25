"""Reading the lines of input files."""
import os

from kitchenlib import words
from kitchenlib.errors import file_error


def read_lines(path):
    """The meaningful lines of a file as (line number, normalized text)."""
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as handle:
            text = handle.read()
    except OSError:
        raise file_error(path, 0)
    result = []
    number = 0
    for raw in text.split("\n"):
        number += 1
        line = words.normalize(raw)
        if line != "" and not line.startswith("#"):
            result.append((number, line))
    return result


def exists(path):
    return os.path.exists(path)
