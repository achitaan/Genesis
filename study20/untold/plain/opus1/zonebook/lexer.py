"""Splits zone files and CHANGES into entries and fields."""

import re
from collections import namedtuple

from errors import Unreadable

Field = namedtuple("Field", "text quoted")

# line: where the entry starts, from 1; indented: it starts with a blank.
Entry = namedtuple("Entry", "line indented fields")

TOKEN = re.compile(r'[ \t]+|;.*|"(?P<string>[^"]*)"|(?P<bracket>[()])|(?P<word>[^ \t()";]+)')


def read_entries(text, brackets=True):
    """Yields the entries that have fields. Without brackets, ( and ) are
    errors. Raises Unreadable when it comes to a faulty entry."""
    entry = None  # the one that is open because of a (
    for number, line in enumerate(text.split("\n"), 1):
        opened = entry is not None
        if not opened:
            entry = Entry(number, line[:1] in (" ", "\t"), [])
        position = 0
        while position < len(line):
            match = TOKEN.match(line, position)
            if not match:  # a string that is not closed
                raise Unreadable(entry.line)
            position = match.end()
            if match["string"] is not None:
                entry.fields.append(Field(match["string"], True))
            elif match["word"]:
                entry.fields.append(Field(match["word"], False))
            elif match["bracket"]:
                if not brackets or opened == (match["bracket"] == "("):
                    raise Unreadable(entry.line)
                opened = not opened
        if not opened:
            if entry.fields:
                yield entry
            entry = None
    if entry is not None:
        raise Unreadable(entry.line)
