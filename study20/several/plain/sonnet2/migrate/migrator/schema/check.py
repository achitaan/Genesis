"""Finds the problems of a schema whose lines could all be read."""


def find_problems(schema):
    """(line, text) for every problem, in the order to be printed."""
    problems = []
    seen_tables = set()
    seen_indexes = set()
    for table in schema.tables:
        problems += _table_problems(schema, table, table.name in seen_tables)
        seen_tables.add(table.name)
        seen_columns = set()
        for column in table.columns:
            problems += _column_problems(schema, table, column,
                                         column.name in seen_columns)
            seen_columns.add(column.name)
        for index in table.indexes:
            problems += [(index.line, f"unknown column {table.name}.{name}")
                         for name in index.columns if name not in seen_columns]
            if index.name in seen_indexes:
                problems.append((index.line, f"duplicate index {index.name}"))
            seen_indexes.add(index.name)
    # The sort is stable: problems of one line keep the order found above.
    return sorted(problems, key=lambda problem: problem[0])


def _table_problems(schema, table, duplicate):
    texts = []
    if duplicate:
        texts.append(f"duplicate table {table.name}")
    if not table.columns:
        texts.append(f"table {table.name} has no columns")
    elif sum(column.key for column in table.columns) != 1:
        texts.append(f"table {table.name} needs one key")
    if _leads_back(schema, table.name):
        texts.append(f"circular reference {table.name}")
    return [(table.line, text) for text in texts]


def _referred(schema, name):
    """The other tables that table name refers to."""
    table = schema.table(name)
    if table is None:
        return []
    return [column.reference.table for column in table.columns
            if column.reference and column.reference.table != name]


def _leads_back(schema, start):
    seen = set()
    pending = _referred(schema, start)
    while pending:
        name = pending.pop()
        if name == start:
            return True
        if name not in seen:
            seen.add(name)
            pending += _referred(schema, name)
    return False


def _column_problems(schema, table, column, duplicate):
    full = f"{table.name}.{column.name}"
    texts = []
    if duplicate:
        texts.append(f"duplicate column {full}")
    if column.default is not None and not _fits(column.default, column.type):
        texts.append(f"bad default {full}")
    if column.reference:
        target_table = schema.table(column.reference.table)
        target = target_table and target_table.column(column.reference.column)
        if target is None:
            texts.append(f"unknown reference {column.reference}")
        elif not target.key:
            texts.append(f"{column.reference} is not a key")
        elif target.type != column.type:
            texts.append(f"type of {full} differs from {column.reference}")
    return [(column.line, text) for text in texts]


def _fits(value, column_type):
    is_text = value.startswith("'")
    is_boolean = value in ("true", "false")
    if column_type == "bool":
        return is_boolean
    if column_type in ("int", "bigint") or column_type.startswith("decimal"):
        if is_text or is_boolean:
            return False
        return column_type.startswith("decimal") or "." not in value
    if not is_text:
        return False
    if column_type.startswith("varchar"):
        limit = int(column_type[len("varchar("):-1])
        return len(value[1:-1].replace("''", "'")) <= limit
    return True
