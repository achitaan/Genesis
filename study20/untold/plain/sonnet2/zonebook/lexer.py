"""Splitting a line into fields: blanks, comments, quoted strings and parentheses."""
import re
from dataclasses import dataclass

from errors import Invalid

PIECE = re.compile(r'[ \t]+|;.*|"[^"]*"|[()]|[^ \t()";]+|"')


@dataclass(frozen=True)
class Token:
    text: str
    quoted: bool = False


def split_lines(content):
    lines = content.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    return [line[:-1] if line.endswith("\r") else line for line in lines]


def tokens(line):
    """The fields of a line; parentheses come as the strings "(" and ")"."""
    for piece in PIECE.findall(line):
        if piece[0] in " \t;":
            continue
        if piece == '"':
            raise Invalid()  # no closing quote
        if piece in ("(", ")"):
            yield piece
        elif piece[0] == '"':
            yield Token(piece[1:-1], True)
        else:
            yield Token(piece)
