"""Reading and writing UTF-8 text; bytes that are not UTF-8 survive unchanged."""

import sys

_ENCODING = {"encoding": "utf-8", "errors": "surrogateescape"}


def prepare_streams():
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(**_ENCODING, newline="\n")


def read_text(path):
    with open(path, newline="", **_ENCODING) as file:
        return file.read()


def write_lines(path, lines):
    with open(path, "w", newline="", **_ENCODING) as file:
        file.writelines(line + "\n" for line in lines)
