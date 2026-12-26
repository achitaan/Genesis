"""Splitting text into entries and fields, as in zone files and files of changes."""

import re
from typing import NamedTuple

BLANKS = " \t"
_PIECE = re.compile(r"""
      (?P<blank> [ \t]+ )
    | (?P<comment> ;[^\n]* )
    | (?P<end> \n )
    | (?P<bracket> [()] )
    | "(?P<quoted> [^"\n]* )"
    | (?P<plain> [^ \t\n()";]+ )
    """, re.VERBOSE)


class Malformed(Exception):
    """The text does not follow the rules."""


class UnreadableLine(Malformed):
    """The entry that starts on this line does not follow the rules."""

    def __init__(self, line):
        super().__init__(f"line {line}")
        self.line = line


class Field(NamedTuple):
    text: str
    quoted: bool = False


class Entry(NamedTuple):
    line: int               # where it starts, counted from 1
    after_blank: bool       # it starts with a blank
    in_first_column: bool   # its first field starts in the first column
    fields: list


def read_entries(text, brackets):
    """Yield every entry that has fields.

    With `brackets` an entry may take several lines inside ( ), without they are malformed.
    Raise UnreadableLine when the first malformed entry is reached.
    """
    position = 0
    line = 1
    while position < len(text):
        start, first_line = position, line
        fields = []
        first_field = None
        inside = False
        while position < len(text):
            piece = _PIECE.match(text, position)
            if not piece:       # a quote that is not closed on its line
                raise UnreadableLine(first_line)
            kind = piece.lastgroup
            if kind in ("quoted", "plain"):
                if first_field is None:
                    first_field = position
                fields.append(Field(piece[kind], kind == "quoted"))
            elif kind == "bracket":
                if not brackets or inside == (piece[0] == "("):
                    raise UnreadableLine(first_line)
                inside = not inside
            position = piece.end()
            if kind == "end":
                line += 1
                if not inside:
                    break
        if inside:
            raise UnreadableLine(first_line)
        if fields:
            yield Entry(first_line, text[start] in BLANKS, first_field == start, fields)
