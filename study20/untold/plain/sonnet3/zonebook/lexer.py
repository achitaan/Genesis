"""Splitting text into fields, for zone files and CHANGES files."""
import collections

from errors import Invalid

Field = collections.namedtuple("Field", "text quoted")
BLANKS = " \t"


def scan(line):
    """Yields the Fields of one line and the strings "(" and ")"."""
    at, end = 0, len(line)
    while at < end:
        char = line[at]
        if char in BLANKS:
            at += 1
        elif char == ";":
            return
        elif char in "()":
            yield char
            at += 1
        elif char == '"':
            close = line.find('"', at + 1)
            if close < 0:
                raise Invalid("unclosed quote")
            yield Field(line[at + 1:close], True)
            at = close + 1
        else:
            stop = at
            while stop < end and line[stop] not in ' \t()";':
                stop += 1
            yield Field(line[at:stop], False)
            at = stop


def lines_of(text):
    return [line[:-1] if line.endswith("\r") else line for line in text.split("\n")]
