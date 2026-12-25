"""Reading and writing UTF-8 text; bytes that are not UTF-8 survive unchanged."""

import sys

WHITE_SPACE = " \t\r\n\f\v"


def prepare_streams():
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="surrogateescape", newline="\n")


def read_text(path):
    with open(path, encoding="utf-8", errors="surrogateescape", newline="") as file:
        return file.read()


def write_lines(path, lines):
    with open(path, "w", encoding="utf-8", errors="surrogateescape", newline="") as file:
        file.writelines(line + "\n" for line in lines)
