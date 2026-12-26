"""Problems of a schema whose lines can all be read."""

import re


def _default_fits(column):
    text, kind = column.default, column.type.name
    if kind in ("int", "bigint"):
        return re.fullmatch(r"-?[0-9]+", text)
    if kind == "decimal":
        return re.fullmatch(r"-?[0-9.]+", text)
    if kind == "bool":
        return text in ("true", "false")
    if kind == "enum":
        return text.startswith("'") and text[1:-1] in column.type.words
    length = len(text[1:-1].replace("''", "'"))
    return text.startswith("'") and (kind != "varchar" or length <= column.type.sizes[0])


def _reference_problem(schema, table, column):
    name = ".".join(column.reference)
    other = schema.table(column.reference[0])
    target = other.column(column.reference[1]) if other else None
    if target is None:
        return f"unknown reference {name}"
    if not target.key:
        return f"{name} is not a key"
    if target.type != column.type:
        return f"type of {table.name}.{column.name} differs from {name}"
    return None


def _in_circle(schema, start):
    seen, waiting = set(), [start]
    while waiting:
        for name in waiting.pop().needs():
            if name == start.name:
                return True
            if name not in seen and schema.table(name):
                seen.add(name)
                waiting.append(schema.table(name))
    return False


def _table_problems(schema, table):
    keys = [column for column in table.columns if column.key]
    if schema.table(table.name) is not table:
        yield table.line, f"duplicate table {table.name}"
    if not table.columns:
        yield table.line, f"table {table.name} has no columns"
    elif len(keys) + len(table.key_lines) != 1:
        yield table.line, f"table {table.name} needs one key"
    if _in_circle(schema, table):
        yield table.line, f"circular reference {table.name}"
    for column in table.columns:
        if table.column(column.name) is not column:
            yield column.line, f"duplicate column {table.name}.{column.name}"
        if column.default and not _default_fits(column):
            yield column.line, f"bad default {table.name}.{column.name}"
        problem = _reference_problem(schema, table, column) if column.reference else None
        if problem:
            yield column.line, problem
    yield from _key_problems(table)


def _key_problems(table):
    for key in table.key_lines:
        columns = [(name, table.column(name)) for name in key.columns]
        for name, column in columns:
            if not column:
                yield key.line, f"unknown column {table.name}.{name}"
        for name, column in columns:
            if column and column.null:
                yield key.line, f"key column {table.name}.{name} may be empty"


def _index_problems(schema):
    names = set()
    for table in schema.tables:
        for index in table.indexes:
            for name in index.columns:
                if not table.column(name):
                    yield index.line, f"unknown column {table.name}.{name}"
            if index.name in names:
                yield index.line, f"duplicate index {index.name}"
            names.add(index.name)


def problems(schema):
    """All problems as (place, text), sorted by place."""
    found = [problem for table in schema.tables for problem in _table_problems(schema, table)]
    return sorted(found + list(_index_problems(schema)), key=lambda problem: problem[0])
