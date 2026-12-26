"""Turns changes into lines of SQL."""


def script(changes, comparison, dialect):
    """The SQL lines of the changes found by the comparison."""
    lines = []
    rebuilt = set()
    for change in changes:
        lines += _statements(change, comparison, dialect, rebuilt)
    return lines


def _statements(change, comparison, dialect, rebuilt):
    quote = dialect.quote
    table = change.table.name
    alter_table = f"ALTER TABLE {quote(table)}"
    kind = (change.action, change.what)
    if kind == ("drop", "index"):
        return [dialect.drop_index(change.item)]
    if kind == ("add", "index"):
        return [dialect.create_index(change.item)]
    if kind == ("rename", "table"):
        return [f"ALTER TABLE {quote(change.name)} RENAME TO {quote(change.detail)};"]
    if kind == ("add", "table"):
        return dialect.create_table(table, change.table.columns)
    if kind == ("drop", "table"):
        return [f"DROP TABLE {quote(table)};"]
    if kind == ("rename", "column"):
        return [f"{alter_table} RENAME COLUMN {quote(change.before.name)} "
                f"TO {quote(change.detail)};"]
    column = change.item
    if kind == ("drop", "column"):
        return [f"{alter_table} DROP COLUMN {quote(column.name)};"]
    if kind == ("add", "column"):
        lines = []
        if not column.null and column.default is None:
            lines.append(f"-- {table}.{column.name} needs a value in every row")
        lines.append(f"{alter_table} ADD COLUMN {dialect.definition(column)};")
        return lines
    statements = dialect.alter_column(table, change.before, column)
    if statements is not None:
        return statements
    if table in rebuilt:
        return []
    rebuilt.add(table)
    return _rebuild(change.table, comparison, dialect)


def _rebuild(table, comparison, dialect):
    """Build the table anew, keeping its rows and the indexes that stay."""
    quote = dialect.quote
    temporary = f"new_{table.name}"
    columns = ", ".join(quote(c.name) for c in table.columns)
    staying = set(comparison.old.indexes())
    return [
        *dialect.create_table(temporary, table.columns),
        f"INSERT INTO {quote(temporary)} ({columns}) "
        f"SELECT {columns} FROM {quote(table.name)};",
        f"DROP TABLE {quote(table.name)};",
        f"ALTER TABLE {quote(temporary)} RENAME TO {quote(table.name)};",
        *(dialect.create_index(i) for i in table.indexes if i in staying),
    ]
