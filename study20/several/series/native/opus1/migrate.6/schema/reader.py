"""Reads schema files; everything but their syntax is checked elsewhere."""

from errors import SchemaError
from schema.model import Column, Index, KeyLine, Place, Schema, Table
from schema.paths import included_path, is_include_path, tidy_path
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


def _parse_table(place: Place, words: list[str]) -> Table:
    _require(len(words) >= 2 and is_name(words[1]))
    table = Table(place, words[1], "", [], [], [])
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


def _parse_index(place: Place, table: str, kind: str, text: str) -> Index:
    """An index line; `text` is what follows the word `index` or `unique`."""
    return Index(place, table, _parse_names(text), kind == "unique")


def _parse_key_line(place: Place, text: str) -> KeyLine:
    """A key line; `text` is what follows the word `key`."""
    names = _parse_names(text)
    _require(len(names) >= 2)
    return KeyLine(place, names)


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


def _parse_column(place: Place, words: list[str]) -> Column:
    _require(len(words) >= 2 and is_name(words[0]) and is_type(words[1]))
    column = Column(place, words[0], words[1])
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


def _read_text(path: str) -> str | None:
    """The contents of a file, or None if it cannot be read."""
    try:
        with open(path, encoding="utf-8") as file:
            return file.read()
    except OSError:
        return None


class _SchemaReader:
    """Reads a file and those it includes into one schema."""

    def __init__(self) -> None:
        self.schema = Schema([], [])
        self.known_files: set[str] = set()  # by their tidy paths

    def read_file(self, name: str, text: str) -> None:
        """Takes in the lines of a file, which is printed as `name`."""
        path = tidy_path(name)
        self.known_files.add(path)
        file_number = len(self.schema.files)
        self.schema.files.append(name)
        table: Table | None = None  # the one to which the next line belongs
        for number, raw_line in enumerate(text.split("\n"), 1):
            line = raw_line.replace("\t", " ").strip()
            if not line or line.startswith("#"):
                continue
            place = (file_number, number)
            try:
                words = split_words(line)
                if words[0] == "include":
                    _require(len(words) == 2 and is_include_path(words[1]))
                    self._include(place, included_path(path, words[1]))
                    table = None
                elif words[0] == "table":
                    table = _parse_table(place, words)
                    self.schema.tables.append(table)
                elif table is None:
                    raise _WrongLine("syntax error")
                else:
                    _read_table_line(table, place, line, words)
            except _WrongLine:
                raise SchemaError([f"{self.schema.place_text(place)}: syntax error"])

    def _include(self, place: Place, path: str) -> None:
        if path in self.known_files:
            return
        text = _read_text(path)
        if text is None:
            raise SchemaError([f"{self.schema.place_text(place)}: cannot read {path}"])
        self.read_file(path, text)


def _read_table_line(table: Table, place: Place, line: str, words: list[str]) -> None:
    """Takes in a line that belongs to a table."""
    rest = line[len(words[0]) :]
    if words[0] in ("index", "unique"):
        table.indexes.append(_parse_index(place, table.name, words[0], rest))
    elif words[0] == "key":
        table.key_lines.append(_parse_key_line(place, rest))
    else:
        column = _parse_column(place, words)
        table.columns.append(column)
        if column.is_unique:
            table.indexes.append(Index(place, table.name, [column.name], True))


def read_schema(path: str) -> Schema:
    """The tables of a file and those it includes; raises SchemaError at the first wrong line."""
    text = _read_text(path)
    if text is None:
        raise SchemaError([f"{path}:0: cannot read"])
    reader = _SchemaReader()
    reader.read_file(path, text)
    return reader.schema
