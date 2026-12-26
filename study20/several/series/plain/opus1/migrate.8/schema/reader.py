"""Reads schema files; everything but their syntax is checked elsewhere."""

import posixpath

from errors import SchemaError
from schema.model import Column, Index, KeyLine, Place, Schema, Table
from schema.words import is_name, is_number, is_path, is_quoted, is_truth, is_type, split_words

SYNTAX_ERROR = "syntax error"


class _WrongLine(Exception):
    """A line cannot be taken in; the text of the problem is the message."""


def _require(condition: bool) -> None:
    if not condition:
        raise _WrongLine(SYNTAX_ERROR)


def _is_note(text: str) -> bool:
    return is_quoted(text) and text != "''"


def _parse_table(place: Place, words: list[str]) -> Table:
    _require(len(words) >= 2 and is_name(words[1]))
    table = Table(place, words[1], "", [], [])
    rest = words[2:]
    if len(rest) >= 2 and rest[0] == "was":
        _require(is_name(rest[1]))
        table.former_name = rest[1]
        rest = rest[2:]
    if len(rest) >= 2 and rest[0] == "note":
        _require(_is_note(rest[1]))
        table.note = rest[1]
        rest = rest[2:]
    _require(not rest)
    return table


def _parse_names(text: str) -> list[str]:
    """Names separated by commas, none of them twice."""
    names = [part.strip() for part in text.split(",")]
    _require(all(is_name(name) for name in names) and len(set(names)) == len(names))
    return names


def _parse_key(place: Place, text: str) -> KeyLine:
    names = _parse_names(text)
    _require(len(names) > 1)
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
        _require(_is_note(value))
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


class _Reader:
    """Reads a file and those that it includes into one schema."""

    def __init__(self) -> None:
        self.schema = Schema([])
        self.begun: set[str] = set()  # the files by their normal names
        self.table: Table | None = None  # the one to which the next line belongs

    def read_file(self, name: str) -> None:
        """Reads a file unless that has begun already; raises OSError if it cannot."""
        normal_name = posixpath.normpath(name)
        if normal_name in self.begun:
            return
        with open(name, encoding="utf-8") as file:
            text = file.read()
        self.begun.add(normal_name)
        self.schema.files.append(name)
        file_number = len(self.schema.files) - 1
        self.table = None
        for number, raw_line in enumerate(text.split("\n"), 1):
            line = raw_line.replace("\t", " ").strip()
            if not line or line.startswith("#"):
                continue
            try:
                self._read_line(Place(file_number, number), line)
            except _WrongLine as error:
                raise SchemaError([f"{name}:{number}: {error}"])

    def _read_line(self, place: Place, text: str) -> None:
        words = split_words(text)
        if words[0] == "include":
            _require(len(words) == 2 and is_path(words[1]))
            self._include(self.schema.files[place.file], words[1])
            return
        if words[0] == "table":
            self.table = _parse_table(place, words)
            self.schema.tables.append(self.table)
            return
        table = self.table
        if table is None:
            raise _WrongLine(SYNTAX_ERROR)
        rest = text[len(words[0]) :]
        if words[0] in ("index", "unique"):
            is_unique = words[0] == "unique"
            table.indexes.append(Index(place, table.name, _parse_names(rest), is_unique))
        elif words[0] == "key":
            table.key_lines.append(_parse_key(place, rest))
        else:
            column = _parse_column(place, words)
            table.columns.append(column)
            if column.is_unique:
                table.indexes.append(Index(place, table.name, [column.name], True))

    def _include(self, including: str, path: str) -> None:
        name = posixpath.normpath(posixpath.join(posixpath.dirname(including), path))
        try:
            self.read_file(name)
        except OSError:
            raise _WrongLine(f"cannot read {name}")
        self.table = None


def read_schema(path: str) -> Schema:
    """The tables of a file with those it includes.

    Raises SchemaError at the first line that is wrong or includes a file that
    cannot be read.
    """
    reader = _Reader()
    try:
        reader.read_file(path)
    except OSError:
        raise SchemaError([f"{path}:0: cannot read"])
    return reader.schema
