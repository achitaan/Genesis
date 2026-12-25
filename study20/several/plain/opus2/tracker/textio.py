"""Reading and writing UTF-8 text; bytes that are not UTF-8 survive unchanged."""

import re
import sys

WHITE_SPACE = " \t\r\n\f\v"

_ENCODING = {"encoding": "utf-8", "errors": "surrogateescape"}
_SPACE_RUN = re.compile(f"[{WHITE_SPACE}]+")


def prepare_streams():
    sys.stdin.reconfigure(**_ENCODING)
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(**_ENCODING, newline="\n")


def read_text(path):
    with open(path, newline="", **_ENCODING) as file:
        return file.read()


def write_text(path, text):
    with open(path, "w", newline="", **_ENCODING) as file:
        file.write(text)


def single_spaced(text):
    """The text without white space at its ends, runs of it being one space."""
    return _SPACE_RUN.sub(" ", text).strip(" ")
