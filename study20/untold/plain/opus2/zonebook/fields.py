"""Splitting the text of zone and CHANGES files into entries and fields."""
import re
from dataclasses import dataclass
from typing import NamedTuple

from errors import SyntaxFault

_TOKEN = re.compile(r"""
    (?P<blank>[ \t]+)
  | (?P<comment>;[^\n]*)
  | (?P<end>\n)
  | (?P<bracket>[()])
  | "(?P<quoted>[^"\n]*)"
  | (?P<plain>[^ \t\n;()"]+)
""", re.VERBOSE)


class Field(NamedTuple):
    text: str
    quoted: bool = False


@dataclass
class Entry:
    line: int                   # the line on which it starts, from 1
    first_character: str
    fields: list


def split_entries(text, brackets=True):
    """Yields the entries that have fields.

    Without brackets every ( and ) is a fault. A fault is raised as SyntaxFault with the number of
    the line on which its entry starts as the only argument.
    """
    position, line = 0, 1
    while position < len(text):
        entry = Entry(line, text[position], [])
        inside = False
        while True:
            if position == len(text):
                if inside:
                    raise SyntaxFault(entry.line)
                break
            match = _TOKEN.match(text, position)
            if not match:       # a quoted string without its end
                raise SyntaxFault(entry.line)
            position = match.end()
            kind = match.lastgroup
            if kind == "end":
                line += 1
                if not inside:
                    break
            elif kind == "bracket":
                opening = match[0] == "("
                if not brackets or opening == inside:
                    raise SyntaxFault(entry.line)
                inside = opening
            elif kind in ("quoted", "plain"):
                entry.fields.append(Field(match[kind], kind == "quoted"))
        if entry.fields:
            yield entry


def plain_texts(fields):
    """The texts of fields none of which may be quoted."""
    if any(field.quoted for field in fields):
        raise SyntaxFault("a quoted string is not allowed here")
    return [field.text for field in fields]
