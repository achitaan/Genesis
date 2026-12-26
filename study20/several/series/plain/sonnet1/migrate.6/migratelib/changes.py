"""The changes that lead from one schema to another."""


class Change:
    """One change. Which of the fields are set depends on `action` and `what`."""

    def __init__(self, action, what, name, detail="", table=None, column=None, index=None,
                 old_column=None, differs=()):
        self.action = action
        self.what = what
        self.name = name
        self.detail = detail
        self.table = table
        self.column = column
        self.index = index
        self.old_column = old_column
        self.differs = differs  # of an altered column: "type", "null" and so on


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


def old_reference_text(column, renames):
    """The reference of an old column, with the new names of what is kept."""
    if column.ref is None:
        return "none"
    table = column.ref.table
    name = column.ref.column
    if table in renames.tables:
        name = renames.columns[table].get(name, name)
        table = renames.tables[table]
    return table + "." + name


def default_text(column):
    return "none" if column.default is None else column.default


def note_text(holder):
    """The note of a table or column as a change shows it."""
    return "none" if holder.note is None else holder.note


def note_difference(before, holder):
    return "note " + note_text(before) + " -> " + note_text(holder)


def differences(before, column, matching):
    """What differs between a kept column and its old form: (aspect, text) pairs."""
    parts = []
    if before.ctype.text() != column.ctype.text():
        parts.append(("type", "type " + before.ctype.text() + " -> " + column.ctype.text()))
    if before.null != column.null:
        parts.append(("null", "null -> not null" if before.null else "not null -> null"))
    if before.default != column.default:
        parts.append(("default", "default " + default_text(before) + " -> " + default_text(column)))
    if not same_reference(column, before, matching):
        new_text = "none" if column.ref is None else column.ref.text()
        old_text = old_reference_text(before, matching.reversed())
        parts.append(("reference", "reference " + old_text + " -> " + new_text))
    if before.note != column.note:
        parts.append(("note", note_difference(before, column)))
    return parts


def key_changed(before, table, columns):
    """Whether the key of a kept table is another one than before.

    A key of one column never equals one of several, so the way the key is
    written need not be looked at.
    """
    return [columns.get(name) for name in table.key_columns()] != before.key_columns()


def key_change(action, table, names):
    return Change(action, "key", table.name, ", ".join(names), table=table)


def column_changes(before, table, matching, result):
    """The changes within a kept table."""
    columns = matching.columns[table.name]
    new_names = {old: new for new, old in columns.items()}
    changed_key = key_changed(before, table, columns)
    for column in table.columns:
        if column.name in columns and columns[column.name] != column.name:
            old_name = columns[column.name]
            result.append(Change("rename", "column", table.name + "." + old_name, column.name,
                                 table=table, column=column,
                                 old_column=before.column(old_name)))
    if changed_key:
        old_key = [new_names.get(name, name) for name in before.key_columns()]
        result.append(key_change("drop", table, old_key))
    for column in before.columns:
        if column.name not in new_names:
            result.append(Change("drop", "column", table.name + "." + column.name,
                                 table=table, column=column,
                                 differs=("key",) if column.name in before.key_columns() else ()))
    for column in table.columns:
        if column.name not in columns:
            result.append(Change("add", "column", table.name + "." + column.name,
                                 table=table, column=column))
    for column in table.columns:
        if column.name in columns:
            old_column = before.column(columns[column.name])
            parts = differences(old_column, column, matching)
            if parts:
                result.append(Change("alter", "column", table.name + "." + column.name,
                                     "; ".join([text for _, text in parts]),
                                     table=table, column=column, old_column=old_column,
                                     differs=tuple([aspect for aspect, _ in parts])))
    if changed_key:
        result.append(key_change("add", table, table.key_columns()))
    if before.note != table.note:
        result.append(Change("alter", "table", table.name, note_difference(before, table),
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
                result.append(Change("drop", "index", index.name(), table=table, index=index))
    for table in new.tables:
        if table.name in matching.tables and matching.tables[table.name] != table.name:
            result.append(Change("rename", "table", matching.tables[table.name], table.name,
                                      table=table))
    added = [table for table in new.tables if table.name not in matching.tables]
    for table in creation_order(added):
        result.append(Change("add", "table", table.name, table=table))
    for table in new.tables:
        if table.name in matching.tables:
            before = old.by_name[matching.tables[table.name]]
            column_changes(before, table, matching, result)
    for table in new.tables:
        for index in table.indexes:
            if index.identity() not in old_identities:
                result.append(Change("add", "index", index.name(), table=table, index=index))
    dropped = [table for table in old.tables if table.name not in kept_old]
    for table in reversed(creation_order(dropped)):
        result.append(Change("drop", "table", table.name, table=table))
    return result


def shared_indexes(old, table):
    """The indexes of a new table that the old schema has as well."""
    old_identities = set([index.identity() for index in old.indexes()])
    return [index for index in table.indexes if index.identity() in old_identities]
