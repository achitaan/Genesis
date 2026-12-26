"""The SQL for a list of changes."""


def _create_table(dialect, table, name):
    yield "CREATE TABLE %s (" % dialect.quote(name)
    last = len(table.columns) - 1
    for position, column in enumerate(table.columns):
        comma = "," if position < last else ""
        yield "  " + dialect.definition(column) + comma
    yield ");"


def _create_index(dialect, index):
    return "CREATE %sINDEX %s ON %s (%s);" % (
        "UNIQUE " if index.unique else "", dialect.quote(index.name),
        dialect.quote(index.table),
        ", ".join(map(dialect.quote, index.columns)))


def _rebuild_table(dialect, change):
    table = change.table
    new = dialect.quote("new_" + table.name)
    old = dialect.quote(table.name)
    columns = ", ".join(dialect.quote(c.name) for c in table.columns)
    yield from _create_table(dialect, table, "new_" + table.name)
    yield "INSERT INTO %s (%s) SELECT %s FROM %s;" % (
        new, columns, columns, old)
    yield "DROP TABLE %s;" % old
    yield "ALTER TABLE %s RENAME TO %s;" % (new, old)
    for index in change.kept_indexes:
        yield _create_index(dialect, index)


def _statements(dialect, change):
    q = dialect.quote
    table = q(change.table.name)
    kind = change.action, change.what
    if kind == ("drop", "index"):
        yield dialect.drop_index(change.index.name, change.table.name)
    elif kind == ("add", "index"):
        yield _create_index(dialect, change.index)
    elif kind == ("rename", "table"):
        yield "ALTER TABLE %s RENAME TO %s;" % (q(change.old_name), table)
    elif kind == ("add", "table"):
        yield from _create_table(dialect, change.table, change.table.name)
    elif kind == ("drop", "table"):
        yield "DROP TABLE %s;" % table
    elif kind == ("rename", "column"):
        yield "ALTER TABLE %s RENAME COLUMN %s TO %s;" % (
            table, q(change.old_name), q(change.column.name))
    elif kind == ("drop", "column"):
        yield "ALTER TABLE %s DROP COLUMN %s;" % (table, q(change.column.name))
    elif kind == ("add", "column"):
        column = change.column
        if not column.null and column.default is None:
            yield "-- %s.%s needs a value in every row" % (
                change.table.name, column.name)
        yield "ALTER TABLE %s ADD COLUMN %s;" % (
            table, dialect.definition(column))


def as_sql(changes, dialect):
    lines = []
    rebuilt = set()
    for change in changes:
        if change.action != "alter":
            lines += _statements(dialect, change)
        elif not dialect.rebuilds_tables:
            lines += dialect.alter_column(change)
        elif change.table.name not in rebuilt:
            rebuilt.add(change.table.name)
            lines += _rebuild_table(dialect, change)
    return "".join(line + "\n" for line in lines)
