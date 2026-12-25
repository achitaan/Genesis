"""The problems a schema of well formed lines can still have."""


def _default_fits(column):
    value, kind = column.default, column.type
    if value is None:
        return True
    text = value.startswith("'")
    boolean = value in ("true", "false")
    number = not text and not boolean
    if kind in ("int", "bigint"):
        return number and "." not in value
    if kind.startswith("decimal"):
        return number
    if kind == "bool":
        return boolean
    if kind.startswith("varchar"):
        return text and len(value[1:-1].replace("''", "'")) <= int(kind[8:-1])
    return text


def _reference_problem(schema, table, column):
    target_table, target_column = column.ref
    target = schema.table(target_table)
    target = target and target.column(target_column)
    written = "%s.%s" % column.ref
    if target is None:
        return "unknown reference " + written
    if not target.key:
        return written + " is not a key"
    if target.type != column.type:
        return "type of %s.%s differs from %s" % (
            table.name, column.name, written)
    return None


def _is_circular(schema, start):
    def referred(table):
        return [c.ref[0] for c in table.columns
                if c.ref and c.ref[0] != table.name]

    pending, seen = referred(start), set()
    while pending:
        name = pending.pop()
        if name == start.name:
            return True
        table = schema.table(name)
        if name not in seen and table:
            seen.add(name)
            pending.extend(referred(table))
    return False


def problems(schema):
    """[(line, text)] sorted by line and, within a line, by rank."""
    found = []  # (line, rank, text)
    tables = set()
    index_names = set()
    for table in schema.tables:
        def report(line, rank, text):
            found.append((line, rank, text))

        first = table.name not in tables
        tables.add(table.name)
        if not first:
            report(table.line, 0, "duplicate table " + table.name)
        if not table.columns:
            report(table.line, 1, "table %s has no columns" % table.name)
        elif sum(c.key for c in table.columns) != 1:
            report(table.line, 2, "table %s needs one key" % table.name)
        if first and _is_circular(schema, table):
            report(table.line, 3, "circular reference " + table.name)

        columns = set()
        for column in table.columns:
            full = "%s.%s" % (table.name, column.name)
            if column.name in columns:
                report(column.line, 0, "duplicate column " + full)
            columns.add(column.name)
            if not _default_fits(column):
                report(column.line, 1, "bad default " + full)
            if column.ref:
                text = _reference_problem(schema, table, column)
                if text:
                    report(column.line, 2, text)

        for index in table.indexes:
            for name in index.columns:
                if name not in columns:
                    report(index.line, 3,
                           "unknown column %s.%s" % (table.name, name))
            if index.name in index_names:
                report(index.line, 4, "duplicate index " + index.name)
            index_names.add(index.name)
    # the sort is stable, so equal ranks stay in the order written
    return [(line, text)
            for line, _, text in sorted(found, key=lambda f: f[:2])]
