"""Splitting lines into fields, shared by zone files and CHANGES files."""
import re
from typing import NamedTuple

from errors import Invalid

TOKEN = re.compile(r'[ \t]+|;.*|[()]|"(?P<quoted>[^"]*)"|(?P<plain>[^ \t()";]+)|"')


class Field(NamedTuple):
    text: str
    quoted: bool = False


def tokens(line):
    """Yield "(", ")" and Field objects of one line."""
    for match in TOKEN.finditer(line):
        text = match[0]
        if match["quoted"] is not None:
            yield Field(match["quoted"], True)
        elif match["plain"] is not None:
            yield Field(text)
        elif text in ("(", ")"):
            yield text
        elif text == '"':
            raise Invalid("unclosed quote")


class BadEntry(Invalid):
    def __init__(self, line):
        super().__init__("bad entry at line %d" % line)
        self.line = line


def entries(text):
    """Yield (line number, starts with a blank, fields) for every entry with fields."""
    fields, depth, start, indented = [], 0, 0, False
    for number, line in enumerate(text.split("\n"), 1):
        if not depth:
            fields, start, indented = [], number, line[:1] in (" ", "\t")
        try:
            for token in tokens(line):
                if token == "(":
                    if depth:
                        raise Invalid("( inside ( )")
                    depth = 1
                elif token == ")":
                    if not depth:
                        raise Invalid(") without (")
                    depth = 0
                else:
                    fields.append(token)
        except Invalid:
            raise BadEntry(start)
        if not depth and fields:
            yield start, indented, fields
    if depth:
        raise BadEntry(start)


def words(fields):
    """The texts of fields that must not be quoted."""
    if any(f.quoted for f in fields):
        raise Invalid("quoted string where none is allowed")
    return [f.text for f in fields]
