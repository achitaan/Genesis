"""Splitting zone and changes files into fields."""
import re
from dataclasses import dataclass

from errors import Invalid

TOKEN = re.compile(r'[ \t]+|;.*|"(?P<quoted>[^"]*)"|(?P<paren>[()])|(?P<plain>[^ \t()";]+)')


@dataclass
class Field:
    text: str
    quoted: bool = False


@dataclass
class Entry:
    line: int
    indented: bool  # starts with a blank
    directive: bool  # starts with $ in the first column
    fields: list


class LineError(Invalid):
    def __init__(self, line):
        super().__init__(line)
        self.line = line


def lines_of(text):
    return [line[:-1] if line.endswith('\r') else line for line in text.split('\n')]


def scan(line):
    """Yield Field objects and the strings '(' and ')'."""
    position = 0
    while position < len(line):
        match = TOKEN.match(line, position)
        if not match:  # a quote that is not closed
            raise Invalid()
        position = match.end()
        if match['quoted'] is not None:
            yield Field(match['quoted'], True)
        elif match['paren']:
            yield match['paren']
        elif match['plain']:
            yield Field(match['plain'])


def entries(text):
    """The entries of a zone file; raises LineError at the first bad one."""
    entry = None
    inside = False
    for number, line in enumerate(lines_of(text), 1):
        if entry is None:
            entry = Entry(number, line[:1] in (' ', '\t'), line[:1] == '$', [])
        try:
            for token in scan(line):
                if token == '(':
                    if inside:
                        raise Invalid()
                    inside = True
                elif token == ')':
                    if not inside:
                        raise Invalid()
                    inside = False
                else:
                    entry.fields.append(token)
        except Invalid:
            raise LineError(entry.line)
        if not inside:
            if entry.fields:
                yield entry
            entry = None
    if inside:
        raise LineError(entry.line)
