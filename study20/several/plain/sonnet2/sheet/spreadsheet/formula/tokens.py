"""Splits the text after `=` into tokens."""
import re
from typing import NamedTuple

_CORNER = r"\$?[A-Z]\$?[1-9][0-9]{0,2}"
_TOKEN = re.compile(rf"""
      (?P<space>\s+)
    | (?P<function>[A-Z]+(?=\s*\())
    | (?P<reference>{_CORNER}(?::{_CORNER})?)
    | (?P<boolean>TRUE|FALSE)
    | (?P<lost>\#REF!)
    | (?P<number>[0-9]+(?:\.[0-9]+)?)
    | (?P<text>"(?:[^"]|"")*")
    | (?P<sign><>|<=|>=|[=<>&+\-*/(),])
""", re.VERBOSE)


class Token(NamedTuple):
    kind: str
    text: str
    start: int
    end: int


class WrongFormula(Exception):
    pass


def tokenize(source):
    tokens = []
    position = 0
    while position < len(source):
        match = _TOKEN.match(source, position)
        if not match:
            raise WrongFormula()
        if match.lastgroup != "space":
            tokens.append(Token(match.lastgroup, match.group(), position, match.end()))
        position = match.end()
    return tokens
