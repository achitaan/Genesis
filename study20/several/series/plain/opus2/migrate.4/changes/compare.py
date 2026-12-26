"""Works out the changes from one schema to another."""
from changes.change import Change
from changes.matching import Matching
from changes.order import adding_order
from schema.model import Column, Schema, Table


def same_reference(matching: Matching, old: Column, new: Column) -> bool:
    if old.ref_table == "" or new.ref_table == "":
        return old.ref_table == new.ref_table
    if matching.tables.get(new.ref_table, "") != old.ref_table:
        return False
    target = matching.columns.get(new.ref_table + "." + new.ref_column, "")
    return target == old.ref_table + "." + old.ref_column


def old_column_name(matching: Matching, table: Table, column: Column) -> str:
    """The former name of a column of a new table, or empty if it is new."""
    full = matching.columns.get(table.name + "." + column.name, "")
    if full == "":
        return ""
    return full.split(".")[1]


def same_key(matching: Matching, old: Table, new: Table) -> bool:
    sources = [old_column_name(matching, new, new.column(name)) for name in new.key_columns()]
    return sources == old.key_columns()


def old_reference(backwards: Matching, column: Column) -> str:
    """The reference of an old column, with the new names of what is kept."""
    if column.ref_table == "":
        return "none"
    table = backwards.tables.get(column.ref_table, column.ref_table)
    target = backwards.columns.get(column.reference(), "")
    return table + "." + (target.split(".")[1] if target != "" else column.ref_column)


def note_difference(old: str, new: str) -> str:
    return "note " + (old or "none") + " -> " + (new or "none")


def differences(old: Column, new: Column, matching: Matching, backwards: Matching) -> str:
    parts: list[str] = []
    if old.kind != new.kind:
        parts.append("type " + old.kind + " -> " + new.kind)
    if old.null != new.null:
        parts.append("null -> not null" if old.null else "not null -> null")
    if old.default != new.default:
        before = old.default if old.default != "" else "none"
        after = new.default if new.default != "" else "none"
        parts.append("default " + before + " -> " + after)
    if not same_reference(matching, old, new):
        after = new.reference() if new.ref_table != "" else "none"
        parts.append("reference " + old_reference(backwards, old) + " -> " + after)
    if old.note != new.note:
        parts.append(note_difference(old.note, new.note))
    return "; ".join(parts)


def column_change(action: str, table: Table, column: Column, detail: str) -> Change:
    change = Change(action, "column", table.name + "." + column.name, detail, table)
    change.column = column
    return change


def key_change(action: str, table: Table, columns: list[str]) -> Change:
    return Change(action, "key", table.name, ", ".join(columns), table)


def kept_table_changes(old: Table, new: Table, matching: Matching, backwards: Matching,
                       changes: list[Change]) -> None:
    """Step 4 for one table: its columns, its key and its note."""
    key_changed = not same_key(matching, old, new)
    kept: dict[str, str] = {}  # new names by old names
    for column in new.columns:
        source = old_column_name(matching, new, column)
        if source != "":
            kept[source] = column.name
            if source != column.name:
                change = column_change("rename", new, column, column.name)
                change.name = new.name + "." + source
                change.old_name = source
                changes.append(change)
    if key_changed:
        old_key = [kept.get(name, name) for name in old.key_columns()]
        changes.append(key_change("drop", new, old_key))
    for column in old.columns:
        if column.name not in kept:
            change = column_change("drop", new, column, "")
            change.was_in_key = column.name in old.key_columns()
            changes.append(change)
    for column in new.columns:
        if old_column_name(matching, new, column) == "":
            changes.append(column_change("add", new, column, ""))
    for column in new.columns:
        source = old_column_name(matching, new, column)
        if source == "":
            continue
        previous = old.column(source)
        detail = differences(previous, column, matching, backwards)
        if detail != "":
            change = column_change("alter", new, column, detail)
            change.previous = previous
            change.new_reference = not same_reference(matching, previous, column)
            changes.append(change)
    if key_changed:
        changes.append(key_change("add", new, new.key_columns()))
    if old.note != new.note:
        detail = note_difference(old.note, new.note)
        changes.append(Change("alter", "table", new.name, detail, new))


def index_change(action: str, table: Table, position: int) -> Change:
    name = table.indexes[position].name(table.name)
    change = Change(action, "index", name, "", table)
    change.index_position = position
    return change


def compare(old: Schema, new: Schema, matching: Matching) -> list[Change]:
    backwards = matching.reversed()
    old_indexes = old.index_identities()
    new_indexes = new.index_identities()
    changes: list[Change] = []
    for table in old.tables:
        if table.name in backwards.tables:
            for position in range(len(table.indexes)):
                if table.indexes[position].identity(table.name) not in new_indexes:
                    changes.append(index_change("drop", table, position))
    for table in new.tables:
        source = matching.tables.get(table.name, "")
        if source != "" and source != table.name:
            change = Change("rename", "table", source, table.name, table)
            change.old_name = source
            changes.append(change)
    added = [table for table in new.tables if table.name not in matching.tables]
    for table in adding_order(added):
        changes.append(Change("add", "table", table.name, "", table))
    for table in new.tables:
        if table.name in matching.tables:
            before = old.by_name[matching.tables[table.name]]
            kept_table_changes(before, table, matching, backwards, changes)
    for table in new.tables:
        for position in range(len(table.indexes)):
            if table.indexes[position].identity(table.name) not in old_indexes:
                changes.append(index_change("add", table, position))
    dropped = [table for table in old.tables if table.name not in backwards.tables]
    order = adding_order(dropped)
    for position in range(len(order) - 1, -1, -1):
        changes.append(Change("drop", "table", order[position].name, "", order[position]))
    return changes
