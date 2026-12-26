"""Reads the lines of a schema file."""
import re

from .model import Column, Index, Reference, Schema, Table

_NAME = r"[a-z][a-z0-9_]*"
_TABLE = re.compile(rf"table +({_NAME})(?: +was +({_NAME}))?")
_SIZE = r"[1-9][0-9]*"
_SIMPLE_TYPES = ("int", "bigint", "bool", "text", "date", "timestamp")
_WORD = re.compile(r" *('(?:[^']|'')*'(?= |$)|[^ ]+)")
_NUMBER = re.compile(r"-?[0-9]+(?:\.[0-9]+)?")
_TEXT = re.compile(r"'(?:[^']|'')*'")


class BadLine(Exception):
    def __init__(self, line=0):
        super().__init__(line)
        self.line = line


def _require(condition):
    if not condition:
        raise BadLine()


def _name(word):
    _require(re.fullmatch(_NAME, word))
    return word


def _type(word):
    if word in _SIMPLE_TYPES:
        return word
    varchar = re.fullmatch(rf"varchar\(({_SIZE})\)", word)
    if varchar:
        _require(len(varchar[1]) <= 4)
        return word
    decimal = re.fullmatch(rf"decimal\(({_SIZE}),(0|{_SIZE})\)", word)
    _require(decimal and len(decimal[1]) <= 2 and len(decimal[2]) <= 2)
    _require(int(decimal[2]) <= int(decimal[1]) <= 38)
    return word


def _value(word):
    _require(word in ("true", "false") or _NUMBER.fullmatch(word)
             or _TEXT.fullmatch(word))
    return word


def _column(line, number):
    words = _WORD.findall(line)
    _require(len(words) >= 2)
    column = Column(_name(words[0]), _type(words[1]), number)
    unique = False
    seen = set()
    rest = iter(words[2:])

    def argument():
        word = next(rest, None)
        _require(word is not None)
        return word

    for word in rest:
        _require(word not in seen)
        seen.add(word)
        if word == "key":
            column.key = True
        elif word == "null":
            column.null = True
        elif word == "unique":
            unique = True
        elif word == "default":
            column.default = _value(argument())
        elif word == "->":
            parts = argument().split(".")
            _require(len(parts) == 2)
            column.reference = Reference(_name(parts[0]), _name(parts[1]))
        elif word == "was":
            column.was = _name(argument())
        else:
            raise BadLine()
    _require(not (column.key and (column.null or unique)))
    return column, unique


def _add_line(tables, line, number):
    first = line.split(" ", 1)[0]
    if first == "table":
        match = _TABLE.fullmatch(line)
        _require(match)
        tables.append(Table(match[1], number, match[2]))
        return
    _require(tables)
    table = tables[-1]
    if first in ("index", "unique"):
        columns = tuple(_name(part.strip(" ")) for part in line[len(first):].split(","))
        _require(len(set(columns)) == len(columns))
        table.indexes.append(Index(table.name, columns, first == "unique", number))
    else:
        column, unique = _column(line, number)
        table.columns.append(column)
        if unique:
            table.indexes.append(Index(table.name, (column.name,), True, number))


def parse(text):
    tables = []
    for number, line in enumerate(text.split("\n"), 1):
        line = line.replace("\t", " ").strip()
        if not line or line.startswith("#"):
            continue
        try:
            _add_line(tables, line, number)
        except BadLine:
            raise BadLine(number) from None
    return Schema(tables)
