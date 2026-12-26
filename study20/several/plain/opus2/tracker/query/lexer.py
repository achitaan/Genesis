"""Splitting a query into tokens."""

import re
from typing import NamedTuple

from errors import UsageError

WORD, QUOTED, OPERATOR, PARENTHESIS, END = "word", "quoted", "operator", "parenthesis", "end"

_TOKEN = re.compile(
    rf"""[ \t\r\n\f\v]*(?:
        (?P<{WORD}>[\w.-]+)
      | "(?P<{QUOTED}>[^"]*)"
      | (?P<{OPERATOR}>!=|<=|>=|[=~<>])
      | (?P<{PARENTHESIS}>[()])
      | (?P<{END}>\Z)
    )""",
    re.VERBOSE,
)


class Token(NamedTuple):
    kind: str
    text: str


def tokenize(text):
    """The tokens of the query; the last one has the kind END."""
    tokens, position = [], 0
    while not tokens or tokens[-1].kind != END:
        match = _TOKEN.match(text, position)
        if match is None:
            raise UsageError(f"wrong query near {text[position:]!r}")
        tokens.append(Token(match.lastgroup, match[match.lastgroup]))
        position = match.end()
    return tokens
