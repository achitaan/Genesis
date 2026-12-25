"""UTF-8 text; bytes that are not UTF-8 survive unchanged."""

import sys

from errors import FileFormError
from measures.words import single_spaced

_ENCODING = {"encoding": "utf-8", "errors": "surrogateescape"}


def prepare_streams():
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(**_ENCODING, newline="\n")


def read_lines(path):
    """The lines that count, single spaced, as pairs of a line number and a text."""
    try:
        with open(path, newline="", **_ENCODING) as file:
            text = file.read()
    except OSError:
        raise FileFormError(path, 0) from None
    lines = ((number, single_spaced(line)) for number, line in enumerate(text.split("\n"), 1))
    return [(number, line) for number, line in lines if line and not line.startswith("#")]


def write_lines(path, lines):
    with open(path, "w", newline="", **_ENCODING) as file:
        file.writelines(line + "\n" for line in lines)
