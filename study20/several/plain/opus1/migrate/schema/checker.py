"""Finds the problems of a schema whose lines all have the right form."""

import re

INTEGER = re.compile(r"-?[0-9]+")
NUMBER = re.compile(r"-?[0-9]+(\.[0-9]+)?")


def find_problems(schema):
    """Returns pairs of line and text, sorted as they are to be printed."""
    problems = []
    first_tables = {}
    index_names = set()
    for table in schema.tables:
        problems += _table_problems(schema, table, table.name in first_tables)
        first_tables.setdefault(table.name, table)
        column_names = set()
        for column in table.columns:
            repeated = column.name in column_names
            problems += _column_problems(schema, table, column, repeated)
            column_names.add(column.name)
        for index in table.indexes:
            problems += _index_problems(index, column_names, index_names)
            index_names.add(index.name)
    # The sort is stable, so the order within a line stays as it is.
    return sorted(problems, key=lambda problem: problem[0])


def _table_problems(schema, table, repeated):
    texts = []
    if repeated:
        texts.append(f"duplicate table {table.name}")
    if not table.columns:
        texts.append(f"table {table.name} has no columns")
    elif sum(column.key for column in table.columns) != 1:
        texts.append(f"table {table.name} needs one key")
    if _is_circular(schema, table):
        texts.append(f"circular reference {table.name}")
    return [(table.line, text) for text in texts]


def _is_circular(schema, table):
    seen = set()
    waiting = [table]
    while waiting:
        for name in waiting.pop().referred_tables() - seen:
            if name == table.name:
                return True
            seen.add(name)
            target = schema.table(name)
            if target:
                waiting.append(target)
    return False


def _column_problems(schema, table, column, repeated):
    texts = []
    name = f"{table.name}.{column.name}"
    if repeated:
        texts.append(f"duplicate column {name}")
    if column.default is not None and not _default_fits(column.default, column.type):
        texts.append(f"bad default {name}")
    if column.reference:
        texts += _reference_problems(schema, name, column)
    return [(column.line, text) for text in texts]


def _default_fits(default, type_):
    if type_.name in ("int", "bigint"):
        return bool(INTEGER.fullmatch(default))
    if type_.name == "decimal":
        return bool(NUMBER.fullmatch(default))
    if type_.name == "bool":
        return default in ("true", "false")
    if not default.startswith("'"):
        return False
    if type_.name == "varchar":
        return len(default[1:-1].replace("''", "'")) <= type_.sizes[0]
    return True


def _reference_problems(schema, name, column):
    reference = column.reference
    target_table = schema.table(reference.table)
    target = target_table and target_table.column(reference.column)
    if not target:
        return [f"unknown reference {reference}"]
    if not target.key:
        return [f"{reference} is not a key"]
    if target.type != column.type:
        return [f"type of {name} differs from {reference}"]
    return []


def _index_problems(index, column_names, index_names):
    texts = [
        f"unknown column {index.table}.{name}"
        for name in index.columns
        if name not in column_names
    ]
    if index.name in index_names:
        texts.append(f"duplicate index {index.name}")
    return [(index.line, text) for text in texts]
