"""Finds the problems of a schema whose syntax is right."""

from errors import SchemaError
from schema.model import Column, Index, KeyLine, Place, Schema, Table
from schema.reader import read_schema
from schema.words import (
    enum_words,
    is_number,
    is_quoted,
    is_truth,
    is_whole_number,
    quoted_length,
    unquoted,
)


def _is_circular(schema: Schema, start: Table) -> bool:
    """Whether references lead from the table to others and back to it."""
    seen: set[Place] = set()  # tables by their places, as names may occur twice
    waiting = [start]
    while waiting:
        table = waiting.pop()
        for column in table.columns:
            target = schema.find_table(column.reference_table)
            if target is None or target.place == table.place:
                continue
            if target.place == start.place:
                return True
            if target.place not in seen:
                seen.add(target.place)
                waiting.append(target)
    return False


def _table_problems(schema: Schema, table: Table, used_names: set[str]) -> list[str]:
    problems: list[str] = []
    if table.name in used_names:
        problems.append(f"duplicate table {table.name}")
    keys = [column.place for column in table.columns if column.is_key]
    keys.extend([key.place for key in table.key_lines])
    if not table.columns:
        problems.append(f"table {table.name} has no columns")
    elif len(keys) != 1:
        problems.append(f"table {table.name} needs one key")
    if _is_circular(schema, table):
        problems.append(f"circular reference {table.name}")
    return problems


def _is_default_allowed(column: Column) -> bool:
    if column.type in ("int", "bigint"):
        return is_whole_number(column.default)
    if column.type.startswith("decimal"):
        return is_number(column.default)
    if column.type == "bool":
        return is_truth(column.default)
    if not is_quoted(column.default):
        return False
    words = enum_words(column.type)
    if words:
        return unquoted(column.default) in words
    if column.type.startswith("varchar"):
        longest = int(column.type[len("varchar(") : -1])
        return quoted_length(column.default) <= longest
    return True


def _reference_problems(schema: Schema, place: str, column: Column) -> list[str]:
    """At most one problem; `place` is T.C of the column."""
    goal = column.reference()
    table = schema.find_table(column.reference_table)
    if table is None:
        return [f"unknown reference {goal}"]
    target = table.find_column(column.reference_column)
    if target is None:
        return [f"unknown reference {goal}"]
    if not target.is_key:
        return [f"{goal} is not a key"]
    if target.type != column.type:
        return [f"type of {place} differs from {goal}"]
    return []


def _column_problems(
    schema: Schema, table: Table, column: Column, used_names: set[str]
) -> list[str]:
    problems: list[str] = []
    place = f"{table.name}.{column.name}"
    if column.name in used_names:
        problems.append(f"duplicate column {place}")
    if column.default and not _is_default_allowed(column):
        problems.append(f"bad default {place}")
    if column.reference_table:
        problems.extend(_reference_problems(schema, place, column))
    return problems


def _unknown_columns(table: Table, names: list[str]) -> list[str]:
    return [
        f"unknown column {table.name}.{name}"
        for name in names
        if table.find_column(name) is None
    ]


def _key_problems(table: Table, key: KeyLine) -> list[str]:
    problems = _unknown_columns(table, key.columns)
    for name in key.columns:
        column = table.find_column(name)
        if column is not None and column.is_null:
            problems.append(f"key column {table.name}.{name} may be empty")
    return problems


def _index_problems(table: Table, index: Index, used_names: set[str]) -> list[str]:
    problems = _unknown_columns(table, index.columns)
    if index.name() in used_names:
        problems.append(f"duplicate index {index.name()}")
    return problems


def find_problems(schema: Schema) -> list[tuple[Place, str]]:
    """All problems with their places, in the order in which they are printed."""
    problems: list[tuple[Place, str]] = []
    table_names: set[str] = set()
    index_names: set[str] = set()
    for table in schema.tables:
        for text in _table_problems(schema, table, table_names):
            problems.append((table.place, text))
        table_names.add(table.name)
        column_names: set[str] = set()
        for column in table.columns:
            for text in _column_problems(schema, table, column, column_names):
                problems.append((column.place, text))
            column_names.add(column.name)
        for key in table.key_lines:
            for text in _key_problems(table, key):
                problems.append((key.place, text))
        for index in table.indexes:
            for text in _index_problems(table, index, index_names):
                problems.append((index.place, text))
            index_names.add(index.name())
    # Problems of one line keep their order.
    problems.sort(key=lambda problem: problem[0])
    return problems


def load_schema(path: str) -> Schema:
    """Reads and checks a file with those it includes; raises SchemaError if it has problems."""
    schema = read_schema(path)
    problems = find_problems(schema)
    if problems:
        raise SchemaError(
            [f"{schema.files[place.file]}:{place.line}: {text}" for place, text in problems]
        )
    return schema
