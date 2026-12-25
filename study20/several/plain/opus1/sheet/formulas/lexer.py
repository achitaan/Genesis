"""Splits a formula into its parts."""

import re
from typing import NamedTuple

CORNER = r"\$?[A-Z]\$?[1-9][0-9]{0,2}"

TOKEN = re.compile(
    rf"""
      (?P<space>\s+)
    | (?P<number>[0-9]+(?:\.[0-9]+)?)
    | (?P<text>"(?:[^"]|"")*")
    | (?P<reference>{CORNER}(?::{CORNER})?)
    | (?P<broken>\#REF!)
    | (?P<word>[A-Z]+)
    | (?P<sign><>|<=|>=|[-=<>&+*/(),])
    """,
    re.ASCII | re.VERBOSE,
)


class FormulaSyntaxError(Exception):
    """The formula is wrong."""


class Token(NamedTuple):
    kind: str
    text: str


def split_formula(content):
    """Returns the tokens after the first `=`, white space included.

    Their texts joined give what stands after the `=`.
    """
    tokens = []
    position = 1
    while position < len(content):
        match = TOKEN.match(content, position)
        if not match:
            raise FormulaSyntaxError(f"nothing known at {content[position:]!r}")
        tokens.append(Token(match.lastgroup, match[0]))
        position = match.end()
    return tokens
