"""Reads schema files; everything but their syntax is checked elsewhere."""

from errors import SchemaError
from schema.model import Column, Index, KeyLine, Schema, Table
from schema.words import (
    is_name,
    is_note,
    is_number,
    is_quoted,
    is_truth,
    is_type,
    split_words,
)


class _WrongLine(Exception):
    """A line is none of those allowed."""


def _require(condition: bool) -> None:
    if not condition:
        raise _WrongLine("syntax error")


def _parse_table(line: int, words: list[str]) -> Table:
    _require(len(words) >= 2 and is_name(words[1]))
    table = Table(line, words[1], "", [], [], [])
    rest = words[2:]
    if len(rest) >= 2 and rest[0] == "was":
        _require(is_name(rest[1]))
        table.former_name = rest[1]
        rest = rest[2:]
    if len(rest) >= 2 and rest[0] == "note":
        _require(is_note(rest[1]))
        table.note = rest[1]
        rest = rest[2:]
    _require(not rest)
    return table


def _parse_names(text: str) -> list[str]:
    """One or more names separated by commas, none of them twice."""
    names = [part.strip() for part in text.split(",")]
    _require(all(is_name(name) for name in names) and len(set(names)) == len(names))
    return names


def _parse_index(line: int, table: str, kind: str, text: str) -> Index:
    """An index line; `text` is what follows the word `index` or `unique`."""
    return Index(line, table, _parse_names(text), kind == "unique")


def _parse_key_line(line: int, text: str) -> KeyLine:
    """A key line; `text` is what follows the word `key`."""
    names = _parse_names(text)
    _require(len(names) >= 2)
    return KeyLine(line, names)


def _set_modifier_value(column: Column, modifier: str, value: str) -> None:
    """Takes in one of the modifiers that are followed by a word."""
    if modifier == "default":
        _require(is_number(value) or is_truth(value) or is_quoted(value))
        column.default = value
    elif modifier == "was":
        _require(is_name(value))
        column.former_name = value
    elif modifier == "note":
        _require(is_note(value))
        column.note = value
    else:
        table_name, point, column_name = value.partition(".")
        _require(point != "" and is_name(table_name) and is_name(column_name))
        column.reference_table = table_name
        column.reference_column = column_name


def _parse_column(line: int, words: list[str]) -> Column:
    _require(len(words) >= 2 and is_name(words[0]) and is_type(words[1]))
    column = Column(line, words[0], words[1])
    seen: set[str] = set()
    position = 2
    while position < len(words):
        modifier = words[position]
        position += 1
        _require(modifier not in seen)
        seen.add(modifier)
        if modifier == "key":
            column.is_key = True
        elif modifier == "null":
            column.is_null = True
        elif modifier == "unique":
            column.is_unique = True
        else:
            _require(modifier in ("default", "was", "->", "note") and position < len(words))
            _set_modifier_value(column, modifier, words[position])
            position += 1
    _require(not (column.is_key and (column.is_null or column.is_unique)))
    return column


def _read_line(schema: Schema, line: int, text: str) -> None:
    words = split_words(text)
    if words[0] == "table":
        schema.tables.append(_parse_table(line, words))
        return
    _require(len(schema.tables) > 0)
    table = schema.tables[-1]
    if words[0] in ("index", "unique"):
        rest = text[len(words[0]) :]
        table.indexes.append(_parse_index(line, table.name, words[0], rest))
        return
    if words[0] == "key":
        table.key_lines.append(_parse_key_line(line, text[len("key") :]))
        return
    column = _parse_column(line, words)
    table.columns.append(column)
    if column.is_unique:
        table.indexes.append(Index(line, table.name, [column.name], True))


def read_schema(path: str) -> Schema:
    """The tables of a file; raises SchemaError at the first wrong line."""
    try:
        with open(path, encoding="utf-8") as file:
            text = file.read()
    except OSError:
        raise SchemaError([f"{path}:0: cannot read"])
    schema = Schema([])
    for number, raw_line in enumerate(text.split("\n"), 1):
        line = raw_line.replace("\t", " ").strip()
        if not line or line.startswith("#"):
            continue
        try:
            _read_line(schema, number, line)
        except _WrongLine:
            raise SchemaError([f"{path}:{number}: syntax error"])
    return schema
