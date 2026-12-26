"""The schema language: reading it and writing it in its standard form."""

import posixpath
import re

from checker import problems
from errors import BROKEN_SCHEMA, Stop
from model import Column, Index, KeyLine, Place, Schema, Table, Type

NAME = re.compile(r"[a-z][a-z0-9_]*")
TOKEN = re.compile(r"\s*('(?:[^']|'')*'|[^\s']+)(?=\s|$)")
DEFAULT = re.compile(r"'.*'|-?[0-9]+(\.[0-9]+)?|true|false")
SIZED = re.compile(r"(varchar|decimal)\(([1-9][0-9]{0,3})(?:,(0|[1-9][0-9]?))?\)")
NOTE = re.compile(r"'.+'")
INCLUDE = re.compile(r"include +([A-Za-z0-9_.-][A-Za-z0-9_./-]*)")
ENUM = re.compile(r"enum\((.*)\)")
PLAIN_TYPES = {"int", "bigint", "bool", "text", "date", "timestamp"}


class SyntaxProblem(ValueError):
    pass


def _name(text):
    if not NAME.fullmatch(text):
        raise SyntaxProblem(text)
    return text


def _note(text):
    if not NOTE.fullmatch(text):
        raise SyntaxProblem(text)
    return text


def _different(names):
    if len(set(names)) != len(names):
        raise SyntaxProblem(", ".join(names))
    return names


def _type(text):
    if text in PLAIN_TYPES:
        return Type(text)
    match = ENUM.fullmatch(text)
    if match:
        return Type("enum", tuple(_different([_name(word) for word in match[1].split(",")])))
    match = SIZED.fullmatch(text)
    if not match:
        raise SyntaxProblem(text)
    name, size, scale = match.group(1), int(match.group(2)), match.group(3)
    if name == "varchar" and scale is None:
        return Type(name, (size,))
    if name == "decimal" and scale is not None and int(scale) <= size <= 38:
        return Type(name, (size, int(scale)))
    raise SyntaxProblem(text)


def _tokens(line):
    found, position = [], 0
    while position < len(line):
        match = TOKEN.match(line, position)
        if not match:
            raise SyntaxProblem(line)
        found.append(match.group(1))
        position = match.end()
    return found


def _table(tokens, number):
    if len(tokens) > 3 and tokens[-2] == "note":
        table = _table(tokens[:-2], number)
        table.note = _note(tokens[-1])
        return table
    if len(tokens) == 2:
        return Table(_name(tokens[1]), number)
    if len(tokens) == 4 and tokens[2] == "was":
        return Table(_name(tokens[1]), number, _name(tokens[3]))
    raise SyntaxProblem("table")


def _names(line):
    """The names after the first word of a line."""
    return _different([_name(part.strip()) for part in line.partition(" ")[2].split(",")])


def _index(table, line, number):
    return Index(table.name, _names(line), line.startswith("unique"), number)


def _key_line(line, number):
    columns = _names(line)
    if len(columns) < 2:
        raise SyntaxProblem(line)
    return KeyLine(columns, number)


def _column(table, tokens, number):
    if len(tokens) < 2:
        raise SyntaxProblem("column")
    column = Column(_name(tokens[0]), _type(tokens[1]), number)
    seen, rest = set(), tokens[2:]
    while rest:
        word = rest.pop(0)
        if word in seen or (word in ("default", "->", "was", "note") and not rest):
            raise SyntaxProblem(word)
        seen.add(word)
        if word == "key":
            column.key = True
        elif word == "null":
            column.null = True
        elif word == "unique":
            table.indexes.append(Index(table.name, [column.name], True, number))
        elif word == "default":
            column.default = rest.pop(0)
            if not DEFAULT.fullmatch(column.default):
                raise SyntaxProblem(word)
        elif word == "->":
            other, _, name = rest.pop(0).partition(".")
            column.reference = _name(other), _name(name)
        elif word == "was":
            column.was = _name(rest.pop(0))
        elif word == "note":
            column.note = _note(rest.pop(0))
        else:
            raise SyntaxProblem(word)
    if column.key and seen & {"null", "unique"}:
        raise SyntaxProblem("key")
    return column


def _table_line(table, tokens, line, place):
    """Read one of the lines that belong to a table."""
    if table is None:
        raise SyntaxProblem(line)
    if tokens[0] in ("index", "unique"):
        table.indexes.append(_index(table, line, place))
    elif tokens[0] == "key":
        table.key_lines.append(_key_line(line, place))
    else:
        table.columns.append(_column(table, tokens, place))


def _lines(path):
    with open(path, encoding="ascii") as handle:
        return handle.read().split("\n")


def _include(schema, line, place):
    match = INCLUDE.fullmatch(line)
    if not match:
        raise SyntaxProblem(line)
    path = posixpath.normpath(posixpath.join(posixpath.dirname(place.path), match[1]))
    if path in [posixpath.normpath(file) for file in schema.files]:
        return
    try:
        lines = _lines(path)
    except OSError:
        raise Stop(BROKEN_SCHEMA, [f"{place}: cannot read {path}"])
    _parse(schema, lines, path)


def _parse(schema, lines, path):
    """Add the tables of a file, and of those that it includes, to the schema."""
    file, table = len(schema.files), None
    schema.files.append(path)
    for number, line in enumerate(lines, 1):
        line = line.strip().replace("\t", " ")
        if not line or line.startswith("#"):
            continue
        place = Place(file, number, path)
        try:
            tokens = _tokens(line)
            if tokens[0] == "include":
                table = None
                _include(schema, line, place)
            elif tokens[0] == "table":
                table = _table(tokens, place)
                schema.tables.append(table)
            else:
                _table_line(table, tokens, line, place)
        except SyntaxProblem:
            raise Stop(BROKEN_SCHEMA, [f"{place}: syntax error"])


def read_schema(path, optional=False):
    """Read and check a schema; a missing optional file is an empty schema."""
    schema = Schema()
    try:
        lines = _lines(path)
    except OSError:
        if optional:
            return schema
        raise Stop(BROKEN_SCHEMA, [f"{path}:0: cannot read"])
    _parse(schema, lines, path)
    found = problems(schema)
    if found:
        raise Stop(BROKEN_SCHEMA, [f"{place}: {text}" for place, text in found])
    return schema


def _column_line(column):
    words = [column.name, str(column.type)]
    words += ["key"] if column.key else []
    words += ["null"] if column.null else []
    words += ["default", column.default] if column.default else []
    words += ["->", ".".join(column.reference)] if column.reference else []
    words += ["note", column.note] if column.note else []
    return "  " + " ".join(words)


def standard_form(schema):
    lines = []
    for table in schema.tables:
        lines += [""] if lines else []
        lines.append(f"table {table.name}" + (f" note {table.note}" if table.note else ""))
        lines += [_column_line(column) for column in table.columns]
        lines += [f"  key {', '.join(key.columns)}" for key in table.key_lines]
        for index in table.indexes:
            lines.append(f"  {'unique' if index.unique else 'index'} {', '.join(index.columns)}")
    return lines
