"""Splitting a formula into tokens."""
import re
from dataclasses import dataclass

_CORNER = r"\$?[A-Z]\$?[1-9][0-9]{0,2}"
_END = r"(?![A-Za-z0-9_.$])"
_TOKEN = re.compile(
    r'(?P<string>"(?:[^"]|"")*")'
    r"|(?P<referr>\#REF!)"
    r"|(?P<ref>%(corner)s(?::%(corner)s)?%(end)s)"
    r"|(?P<number>[0-9]+(?:\.[0-9]+)?%(end)s)"
    r"|(?P<word>[A-Z]+%(end)s)"
    r"|(?P<sign><>|<=|>=|[=<>&+\-*/(),])" % {"corner": _CORNER, "end": _END})
_SPACE = re.compile(r"\s*")


class WrongFormula(Exception):
    pass


@dataclass
class Token:
    kind: str
    text: str
    start: int
    end: int


def tokens(formula):
    result = []
    position = _SPACE.match(formula).end()
    while position < len(formula):
        match = _TOKEN.match(formula, position)
        if not match:
            raise WrongFormula
        result.append(Token(match.lastgroup, match[0], position, match.end()))
        position = _SPACE.match(formula, match.end()).end()
    return result
