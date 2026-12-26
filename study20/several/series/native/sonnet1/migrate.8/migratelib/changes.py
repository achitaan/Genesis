"""The changes that lead from one schema to another."""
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
        self.in_old_key = False  # of a dropped column
        self.ref_changed = False  # of an altered column
        self.note_changed = False  # of an altered column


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


def new_names_of(columns):
    """For a dict from new name to old name, the one from old name to new."""
    result = {}
    for name in columns:
        result[columns[name]] = name
    return result


def old_reference_text(column, matching):
    """The reference of a column of the old schema, in the new names where kept."""
    if column.ref is None:
        return "none"
    table = column.ref.table
    name = column.ref.column
    tables = new_names_of(matching.tables)
    if table in tables:
        table = tables[table]
        name = new_names_of(matching.columns[table]).get(name, name)
    return table + "." + name


def default_text(column):
    return "none" if column.default is None else column.default


def differences(before, column):
    """What differs in type, null and default."""
    parts = []
    if before.ctype.text() != column.ctype.text():
        parts.append("type " + before.ctype.text() + " -> " + column.ctype.text())
    if before.null != column.null:
        parts.append("null -> not null" if before.null else "not null -> null")
    if before.default != column.default:
        parts.append("default " + default_text(before) + " -> " + default_text(column))
    return parts


def note_difference(before, now):
    """For two tables or columns whose notes differ."""
    old_note = "none" if before.note == "" else before.note
    new_note = "none" if now.note == "" else now.note
    return "note " + old_note + " -> " + new_note


def alter_change(before, table, column, matching):
    """The change of a kept column, or None if nothing differs."""
    parts = differences(before, column)
    ref_changed = not same_reference(column, before, matching)
    if ref_changed:
        new_reference = "none" if column.ref is None else column.ref.text()
        parts.append("reference " + old_reference_text(before, matching) + " -> " + new_reference)
    note_changed = before.note != column.note
    if note_changed:
        parts.append(note_difference(before, column))
    if len(parts) == 0:
        return None
    change = make_change("alter", "column", table.name + "." + column.name, "; ".join(parts),
                         table=table, column=column, old_column=before)
    change.ref_changed = ref_changed
    change.note_changed = note_changed
    return change


def table_changes(before, table, matching, result):
    """The changes of the columns and the key of a kept table."""
    columns = matching.columns[table.name]
    new_names = new_names_of(columns)
    old_key = before.key_names()
    new_key = table.key_names()
    key_changed = [columns.get(name, "") for name in new_key] != old_key
    for column in table.columns:
        if column.name in columns and columns[column.name] != column.name:
            old_name = columns[column.name]
            result.append(make_change("rename", "column", table.name + "." + old_name, column.name,
                                      table=table, column=column,
                                      old_column=before.column(old_name)))
    if key_changed:
        detail = ", ".join([new_names.get(name, name) for name in old_key])
        result.append(make_change("drop", "key", table.name, detail, table=table))
    for column in before.columns:
        if column.name not in new_names:
            change = make_change("drop", "column", table.name + "." + column.name,
                                 table=table, column=column)
            change.in_old_key = before.in_key(column)
            result.append(change)
    for column in table.columns:
        if column.name not in columns:
            result.append(make_change("add", "column", table.name + "." + column.name,
                                      table=table, column=column))
    for column in table.columns:
        if column.name in columns:
            change = alter_change(before.column(columns[column.name]), table, column, matching)
            if change is not None:
                result.append(change)
    if key_changed:
        result.append(make_change("add", "key", table.name, ", ".join(new_key), table=table))
    if before.note != table.note:
        result.append(make_change("alter", "table", table.name, note_difference(before, table),
                                  table=table))


def compare(old, new, matching):
    """The list of changes from `old` to `new`, in the order they are made."""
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
            table_changes(before, table, matching, result)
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
