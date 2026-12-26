"""Turns the text of a schema file into a Schema, without checking its sense."""

import re

from schema.model import Column, Index, Reference, Schema, Table, Type

NAME = r"[a-z][a-z0-9_]*"
END = r"(?= |$)"

TABLE_LINE = re.compile(rf"table +({NAME})(?: +was +({NAME}))?")
INDEX_LINE = re.compile(rf"(index|unique) +({NAME}(?: *, *{NAME})*)")
COLUMN_START = re.compile(rf"({NAME}) +([^ ]+)")

SIMPLE_TYPES = ("int", "bigint", "bool", "text", "date", "timestamp")
VARCHAR = re.compile(r"varchar\(([1-9][0-9]{0,3})\)")
DECIMAL = re.compile(r"decimal\(([1-9][0-9]?),(0|[1-9][0-9]?)\)")

MODIFIER = re.compile(
    rf" +(?:(?P<flag>key|null|unique)"
    rf"|default +(?P<default>-?[0-9]+(?:\.[0-9]+)?|true|false|'(?:[^']|'')*')"
    rf"|-> +(?P<table>{NAME})\.(?P<column>{NAME})"
    rf"|was +(?P<was>{NAME})){END}"
)


class SchemaSyntaxError(Exception):
    def __init__(self, line):
        super().__init__(f"syntax error in line {line}")
        self.line = line


def parse_schema(text):
    """Raises SchemaSyntaxError for the first line of a wrong form."""
    schema = Schema()
    for number, line in enumerate(text.split("\n"), 1):
        line = line.replace("\t", " ").strip()
        if not line or line.startswith("#"):
            continue
        try:
            _parse_line(schema, line, number)
        except ValueError:
            raise SchemaSyntaxError(number) from None
    return schema


def _parse_line(schema, line, number):
    keyword = line.split(" ", 1)[0]
    if keyword == "table":
        schema.tables.append(_parse_table(line, number))
        return
    if not schema.tables:
        raise ValueError("a line outside of a table")
    table = schema.tables[-1]
    if keyword in ("index", "unique"):
        table.indexes.append(_parse_index(line, number, table.name))
    else:
        column, unique = _parse_column(line, number)
        table.columns.append(column)
        if unique:
            table.indexes.append(Index(table.name, (column.name,), True, number))


def _match(pattern, text):
    match = pattern.fullmatch(text)
    if not match:
        raise ValueError(f"wrong form: {text!r}")
    return match


def _parse_table(line, number):
    name, was = _match(TABLE_LINE, line).groups()
    return Table(name, number, was)


def _parse_index(line, number, table):
    kind, names = _match(INDEX_LINE, line).groups()
    columns = tuple(name.strip() for name in names.split(","))
    if len(set(columns)) < len(columns):
        raise ValueError("a column stands twice")
    return Index(table, columns, kind == "unique", number)


def _parse_type(text):
    if text in SIMPLE_TYPES:
        return Type(text)
    match = VARCHAR.fullmatch(text)
    if match:
        return Type("varchar", (int(match[1]),))
    precision, scale = map(int, _match(DECIMAL, text).groups())
    if precision > 38 or scale > precision:
        raise ValueError("decimal out of range")
    return Type("decimal", (precision, scale))


def _parse_column(line, number):
    """Returns the column and whether it has the modifier `unique`."""
    start = COLUMN_START.match(line)
    if not start:
        raise ValueError("no column")
    values = _parse_modifiers(line, start.end())
    unique = "unique" in values
    if "key" in values and (unique or "null" in values):
        raise ValueError("key does not go together with null or unique")
    column = Column(
        start[1],
        _parse_type(start[2]),
        number,
        key="key" in values,
        null="null" in values,
        default=values.get("default"),
        reference=values.get("->"),
        was=values.get("was"),
    )
    return column, unique


def _parse_modifiers(line, position):
    """Returns the modifiers from position on, by their first word."""
    values = {}
    while position < len(line):
        match = MODIFIER.match(line, position)
        if not match:
            raise ValueError("no modifier")
        if match["flag"]:
            word, value = match["flag"], True
        elif match["default"]:
            word, value = "default", match["default"]
        elif match["table"]:
            word, value = "->", Reference(match["table"], match["column"])
        else:
            word, value = "was", match["was"]
        if word in values:
            raise ValueError("a modifier stands twice")
        values[word] = value
        position = match.end()
    return values
