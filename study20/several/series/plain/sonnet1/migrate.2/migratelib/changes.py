"""The changes that lead from one schema to another."""
from migratelib.errors import Failure


class Change:
    """One change. Which of the fields are set depends on `action` and `what`."""

    def __init__(self, action, what, name, detail):
        self.action = action
        self.what = what
        self.name = name
        self.detail = detail
        self.table = None
        self.column = None
        self.index = None
        self.old_column = None


def make_change(action, what, name, detail="", table=None, column=None, index=None, old_column=None):
    change = Change(action, what, name, detail)
    change.table = table
    change.column = column
    change.index = index
    change.old_column = old_column
    return change


def creation_order(tables):
    """Tables in an order in which each comes after those it refers to."""
    waiting = list(tables)
    names = set([table.name for table in waiting])
    result = []
    while len(waiting) > 0:
        chosen = 0
        for position in range(len(waiting)):
            table = waiting[position]
            blocked = False
            for column in table.columns:
                if column.ref is not None and column.ref.table != table.name and column.ref.table in names:
                    blocked = True
            if not blocked:
                chosen = position
                break
        table = waiting.pop(chosen)
        names.discard(table.name)
        result.append(table)
    return result


def same_reference(column, before, matching):
    if column.ref is None or before.ref is None:
        return column.ref is None and before.ref is None
    target = column.ref.table
    if target not in matching.tables or matching.tables[target] != before.ref.table:
        return False
    columns = matching.columns[target]
    name = column.ref.column
    return name in columns and columns[name] == before.ref.column


def check_possible(old, new, matching):
    for table in new.tables:
        if table.name not in matching.tables:
            continue
        before = old.by_name[matching.tables[table.name]]
        columns = matching.columns[table.name]
        # A key of one column never equals one of several, so the form is compared too.
        if [columns.get(name) for name in table.key_columns()] != before.key_columns():
            raise Failure(4, ["cannot change the key of " + table.name])
        for column in table.columns:
            if column.name not in columns:
                continue
            if not same_reference(column, before.column(columns[column.name]), matching):
                raise Failure(4, ["cannot change the reference of " + table.name + "." + column.name])


def default_text(column):
    return "none" if column.default is None else column.default


def differences(before, column):
    parts = []
    if before.ctype.text() != column.ctype.text():
        parts.append("type " + before.ctype.text() + " -> " + column.ctype.text())
    if before.null != column.null:
        parts.append("null -> not null" if before.null else "not null -> null")
    if before.default != column.default:
        parts.append("default " + default_text(before) + " -> " + default_text(column))
    return "; ".join(parts)


def column_changes(before, table, columns, result):
    kept = set(columns.values())
    for column in table.columns:
        if column.name in columns and columns[column.name] != column.name:
            old_name = columns[column.name]
            result.append(make_change("rename", "column", table.name + "." + old_name, column.name,
                                      table=table, column=column,
                                      old_column=before.column(old_name)))
    for column in before.columns:
        if column.name not in kept:
            result.append(make_change("drop", "column", table.name + "." + column.name,
                                      table=table, column=column))
    for column in table.columns:
        if column.name not in columns:
            result.append(make_change("add", "column", table.name + "." + column.name,
                                      table=table, column=column))
    for column in table.columns:
        if column.name in columns:
            old_column = before.column(columns[column.name])
            detail = differences(old_column, column)
            if detail != "":
                result.append(make_change("alter", "column", table.name + "." + column.name, detail,
                                          table=table, column=column, old_column=old_column))


def compare(old, new, matching):
    """The list of changes from `old` to `new`, in the order they are made."""
    check_possible(old, new, matching)
    result = []
    kept_old = set(matching.tables.values())
    new_identities = set([index.identity() for index in new.indexes()])
    old_identities = set([index.identity() for index in old.indexes()])
    for table in old.tables:
        if table.name not in kept_old:
            continue
        for index in table.indexes:
            if index.identity() not in new_identities:
                result.append(make_change("drop", "index", index.name(), table=table, index=index))
    for table in new.tables:
        if table.name in matching.tables and matching.tables[table.name] != table.name:
            result.append(make_change("rename", "table", matching.tables[table.name], table.name,
                                      table=table))
    added = [table for table in new.tables if table.name not in matching.tables]
    for table in creation_order(added):
        result.append(make_change("add", "table", table.name, table=table))
    for table in new.tables:
        if table.name in matching.tables:
            before = old.by_name[matching.tables[table.name]]
            column_changes(before, table, matching.columns[table.name], result)
    for table in new.tables:
        for index in table.indexes:
            if index.identity() not in old_identities:
                result.append(make_change("add", "index", index.name(), table=table, index=index))
    dropped = [table for table in old.tables if table.name not in kept_old]
    for table in reversed(creation_order(dropped)):
        result.append(make_change("drop", "table", table.name, table=table))
    return result


def shared_indexes(old, table):
    """The indexes of a new table that the old schema has as well."""
    old_identities = set([index.identity() for index in old.indexes()])
    return [index for index in table.indexes if index.identity() in old_identities]
