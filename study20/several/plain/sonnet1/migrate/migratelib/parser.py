"""Reading the lines of a schema file into the model."""
import re

from .model import Column, Index, Schema, Table

NAME = r"[a-z][a-z0-9_]*"
_NAME = re.compile(NAME)
_REFERENCE = re.compile(r"(%s)\.(%s)" % (NAME, NAME))
_TYPE = re.compile(
    r"int|bigint|bool|text|date|timestamp|varchar\([1-9][0-9]{0,3}\)"
    r"|decimal\(([1-9][0-9]?),(0|[1-9][0-9]?)\)")
_VALUE = re.compile(r"-?[0-9]+(\.[0-9]+)?|true|false|'([^']|'')*'")
_WORD = re.compile(r" *('(?:[^']|'')*'|[^ ']+)(?= |$)")


class SyntaxProblem(Exception):
    def __init__(self, line):
        super().__init__(line)
        self.line = line


class _Wrong(Exception):
    pass


def _require(condition):
    if not condition:
        raise _Wrong


def _is_name(word):
    return _NAME.fullmatch(word) is not None


def _words(line):
    words, position = [], 0
    while position < len(line):
        match = _WORD.match(line, position)
        _require(match)
        words.append(match[1])
        position = match.end()
    return words


def _type(word):
    match = _TYPE.fullmatch(word)
    _require(match)
    if match[1]:
        precision, scale = int(match[1]), int(match[2])
        _require(precision <= 38 and scale <= precision)
    return word


def _table(line, number):
    words = line.split()
    _require(len(words) in (2, 4) and _is_name(words[1]))
    table = Table(words[1], number)
    if len(words) == 4:
        _require(words[2] == "was" and _is_name(words[3]))
        table.was = words[3]
    return table


def _index(table, rest, unique, number):
    columns = tuple(part.strip(" ") for part in rest.split(","))
    _require(all(_is_name(c) for c in columns))
    _require(len(set(columns)) == len(columns))
    table.indexes.append(Index(table.name, columns, unique, number))


def _column(table, line, number):
    words = _words(line)
    _require(len(words) >= 2 and _is_name(words[0]))
    column = Column(words[0], _type(words[1]), number)
    rest = iter(words[2:])
    seen = set()
    for word in rest:
        _require(word not in seen)
        seen.add(word)
        if word in ("key", "null", "unique"):
            setattr(column, word, True)
            continue
        value = next(rest, None)
        _require(value is not None)
        if word == "default":
            _require(_VALUE.fullmatch(value))
            column.default = value
        elif word == "->":
            match = _REFERENCE.fullmatch(value)
            _require(match)
            column.ref = match[1], match[2]
        else:
            _require(word == "was" and _is_name(value))
            column.was = value
    _require(not (column.key and (column.null or column.unique)))
    table.columns.append(column)
    if column.unique:
        table.indexes.append(
            Index(table.name, (column.name,), True, number))


def parse(text):
    schema = Schema()
    for number, raw in enumerate(text.split("\n"), 1):
        line = raw.strip().replace("\t", " ")
        if not line or line.startswith("#"):
            continue
        word, _, rest = line.partition(" ")
        try:
            if word == "table":
                schema.tables.append(_table(line, number))
                continue
            _require(schema.tables)
            if word in ("index", "unique"):
                _index(schema.tables[-1], rest, word == "unique", number)
            else:
                _column(schema.tables[-1], line, number)
        except _Wrong:
            raise SyntaxProblem(number)
    return schema
