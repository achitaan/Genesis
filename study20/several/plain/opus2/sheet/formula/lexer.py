"""Splitting a formula into tokens."""

import re
from typing import NamedTuple

from formula.reference import CORNER_PATTERN, LOST

SPACE, NUMBER, TEXT, REFERENCE, WORD, SIGN, END = "space", "number", "text", "reference", "word", "sign", "end"

_TOKEN = re.compile(
    "|".join(
        f"(?P<{kind}>{pattern})"
        for kind, pattern in (
            (SPACE, r"[ \t\r\n\f\v]+"),
            (NUMBER, r"[0-9]+(?:\.[0-9]+)?"),
            (TEXT, r'"(?:[^"]|"")*"'),
            (REFERENCE, rf"{CORNER_PATTERN}(?::{CORNER_PATTERN})?|{LOST}"),
            (WORD, r"[A-Z]+"),
            (SIGN, r"<>|<=|>=|[-+*/&=<>(),]"),
        )
    )
)


class FormulaSyntaxError(Exception):
    """The formula is wrong."""


class Token(NamedTuple):
    kind: str
    text: str


def tokenize(text, keep_space=False):
    """The tokens of a formula without its `=`.

    Pieces that must not touch, as in `A1000`, become two tokens in a row, which no
    expression allows.
    """
    tokens = []
    position = 0
    while position < len(text):
        match = _TOKEN.match(text, position)
        if match is None:
            raise FormulaSyntaxError
        if keep_space or match.lastgroup != SPACE:
            tokens.append(Token(match.lastgroup, match[0]))
        position = match.end()
    return tokens
