"""Splits zone files and changes files into entries and fields."""
import re
from collections import namedtuple

from errors import FormError

# plain is False for a quoted string, whose text is without the quotes
Field = namedtuple("Field", "text plain")
# line: where it starts; indented: it starts with a blank;
# at_margin: its first field starts in the first column
Entry = namedtuple("Entry", "line indented at_margin fields")

TOKEN = re.compile(r"""
    (?P<blanks>[ \t]+ | ;[^\n]*) | (?P<newline>\n) | (?P<bracket>[()])
  | "(?P<quoted>[^"\n]*)" | (?P<plain>[^ \t\n();"]+)""", re.VERBOSE)


class BadEntry(FormError):
    """An entry that cannot be split into fields."""

    def __init__(self, line):
        super().__init__(line)
        self.line = line


def split_entries(text, allow_brackets):
    """Yield the entries that have fields; raises BadEntry at a faulty one."""
    position, line = 0, 1
    while position < len(text):
        start, first_line = position, line
        fields, field_start = [], None
        in_brackets = False
        while position < len(text):
            match = TOKEN.match(text, position)
            if match is None:  # a quote that is not closed
                raise BadEntry(first_line)
            position = match.end()
            kind = match.lastgroup
            if kind == "newline":
                line += 1
                if not in_brackets:
                    break
            elif kind == "bracket":
                if not allow_brackets or in_brackets == (match.group() == "("):
                    raise BadEntry(first_line)
                in_brackets = not in_brackets
            elif kind != "blanks":
                if field_start is None:
                    field_start = match.start()
                fields.append(Field(match.group(kind), kind == "plain"))
        if in_brackets:
            raise BadEntry(first_line)
        if fields:
            yield Entry(first_line, text[start] in " \t", field_start == start, fields)


def plain_text(field):
    """The text of a field that must not be quoted."""
    if not field.plain:
        raise FormError()
    return field.text
