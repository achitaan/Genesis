"""Finds the problems of a schema whose lines all have the right form."""

from schema.model import Column, Index, KeyLine, Schema, Table
from schema.words import enum_words, is_number, is_quoted, unquote


class Problem:
    def __init__(self, line: int, text: str) -> None:
        self.file = 0
        self.line = line
        self.text = text


def find_problems(schema: Schema) -> list[Problem]:
    """All problems, sorted by file and line."""
    problems: list[Problem] = []
    table_names: set[str] = set()
    index_names: set[str] = set()
    for table in schema.tables:
        found = len(problems)
        check_table(schema, table, table_names, problems)
        table_names.add(table.name)
        column_names: set[str] = set()
        for column in table.columns:
            check_column(schema, table, column, column_names, problems)
            column_names.add(column.name)
        for key_line in table.key_lines:
            check_key_line(table, key_line, problems)
        for index in table.indexes:
            check_index(index, column_names, index_names, problems)
            index_names.add(index.name())
        # All lines of a table stand in the same file.
        for problem in problems[found:]:
            problem.file = table.file
    # The sort is stable: what was found first in a line stays first.
    problems.sort(key=lambda problem: (problem.file, problem.line))
    return problems


def check_table(schema: Schema, table: Table, names: set[str], problems: list[Problem]) -> None:
    if table.name in names:
        problems.append(Problem(table.line, "duplicate table " + table.name))
    keys = len([column for column in table.columns if column.key]) + len(table.key_lines)
    if not table.columns:
        problems.append(Problem(table.line, f"table {table.name} has no columns"))
    elif keys != 1:
        problems.append(Problem(table.line, f"table {table.name} needs one key"))
    if is_circular(schema, table):
        problems.append(Problem(table.line, "circular reference " + table.name))


def is_circular(schema: Schema, start: Table) -> bool:
    """Whether the references to other tables lead back to the table."""
    seen: set[str] = set()
    waiting = start.referred_tables()
    while waiting:
        name = waiting.pop()
        if name == start.name:
            return True
        table = schema.find(name)
        if table is not None and name not in seen:
            seen.add(name)
            waiting.extend(table.referred_tables())
    return False


def check_column(
    schema: Schema, table: Table, column: Column, names: set[str], problems: list[Problem]
) -> None:
    full_name = table.name + "." + column.name
    if column.name in names:
        problems.append(Problem(column.line, "duplicate column " + full_name))
    if column.default != "" and not default_fits(column.type, column.default):
        problems.append(Problem(column.line, "bad default " + full_name))
    fault = reference_fault(schema, full_name, column)
    if fault != "":
        problems.append(Problem(column.line, fault))


def default_fits(type_name: str, value: str) -> bool:
    if type_name == "int" or type_name == "bigint":
        return is_number(value) and "." not in value
    if type_name.startswith("decimal"):
        return is_number(value)
    if type_name.startswith("enum"):
        return is_quoted(value) and unquote(value) in enum_words(type_name)
    if type_name == "bool":
        return value == "true" or value == "false"
    if not is_quoted(value):
        return False
    if type_name.startswith("varchar"):
        most = int(type_name[len("varchar("):-1])
        return len(value[1:-1].replace("''", "'")) <= most
    return True


def reference_fault(schema: Schema, full_name: str, column: Column) -> str:
    """What is wrong with the reference of a column, or an empty text."""
    reference = column.reference
    if reference is None:
        return ""
    target_name = reference.table + "." + reference.column
    table = schema.find(reference.table)
    target = table.find(reference.column) if table is not None else None
    if target is None:
        return "unknown reference " + target_name
    if not target.key:
        return target_name + " is not a key"
    if target.type != column.type:
        return f"type of {full_name} differs from {target_name}"
    return ""


def check_key_line(table: Table, key_line: KeyLine, problems: list[Problem]) -> None:
    empty: list[str] = []
    for name in key_line.columns:
        column = table.find(name)
        if column is None:
            problems.append(Problem(key_line.line, f"unknown column {table.name}.{name}"))
        elif column.null:
            empty.append(name)
    for name in empty:
        problems.append(Problem(key_line.line, f"key column {table.name}.{name} may be empty"))


def check_index(index: Index, columns: set[str], names: set[str], problems: list[Problem]) -> None:
    for name in index.columns:
        if name not in columns:
            problems.append(Problem(index.line, f"unknown column {index.table}.{name}"))
    if index.name() in names:
        problems.append(Problem(index.line, "duplicate index " + index.name()))
