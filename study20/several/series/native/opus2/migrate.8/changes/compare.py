"""Works out the changes from one schema to another."""
from changes.change import Change
from changes.matching import Matching, match_schemas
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


def same_key(old: Table, new: Table, matching: Matching) -> bool:
    key = [old_column_name(matching, new, new.column(name)) for name in new.key_columns()]
    return key == old.key_columns()


def new_column_name(backwards: Matching, table: str, column: str) -> str:
    """The new name of a column of an old table, or the old one if it is dropped."""
    full = backwards.columns.get(table + "." + column, "")
    if full == "":
        return column
    return full.split(".")[1]


def former_reference(backwards: Matching, old: Column) -> str:
    """What a column referred to, with new names where there are some."""
    if old.ref_table == "":
        return "none"
    table = backwards.tables.get(old.ref_table, old.ref_table)
    return table + "." + new_column_name(backwards, old.ref_table, old.ref_column)


def or_none(text: str) -> str:
    return text if text != "" else "none"


def note_difference(old: str, new: str) -> str:
    return "note " + or_none(old) + " -> " + or_none(new)


def value_differences(old: Column, new: Column) -> list[str]:
    """What differs in type, null and default."""
    parts: list[str] = []
    if old.kind != new.kind:
        parts.append("type " + old.kind + " -> " + new.kind)
    if old.null != new.null:
        parts.append("null -> not null" if old.null else "not null -> null")
    if old.default != new.default:
        parts.append("default " + or_none(old.default) + " -> " + or_none(new.default))
    return parts


def column_change(action: str, table: Table, column: Column, detail: str) -> Change:
    change = Change(action, "column", table.name + "." + column.name, detail, table)
    change.column = column
    return change


def key_change(action: str, table: Table, columns: list[str]) -> Change:
    return Change(action, "key", table.name, ", ".join(columns), table)


def alter_change(old: Column, new: Column, table: Table, matching: Matching,
                 backwards: Matching) -> Change:
    """The change of a kept column; its detail is empty if nothing differs."""
    parts = value_differences(old, new)
    moved = not same_reference(matching, old, new)
    if moved:
        parts.append("reference " + former_reference(backwards, old) + " -> "
                     + or_none(new.reference()))
    if old.note != new.note:
        parts.append(note_difference(old.note, new.note))
    change = column_change("alter", table, new, "; ".join(parts))
    change.previous = old
    change.reference_differs = moved
    return change


def kept_table_changes(old: Table, new: Table, matching: Matching, backwards: Matching,
                   changes: list[Change]) -> None:
    key_differs = not same_key(old, new, matching)
    kept: set[str] = set()
    for column in new.columns:
        source = old_column_name(matching, new, column)
        if source != "":
            kept.add(source)
            if source != column.name:
                change = column_change("rename", new, column, column.name)
                change.name = new.name + "." + source
                change.old_name = source
                changes.append(change)
    if key_differs:
        names = [new_column_name(backwards, old.name, name) for name in old.key_columns()]
        changes.append(key_change("drop", new, names))
    for column in old.columns:
        if column.name not in kept:
            change = column_change("drop", new, column, "")
            change.was_key = column.name in old.key_columns()
            changes.append(change)
    for column in new.columns:
        if old_column_name(matching, new, column) == "":
            changes.append(column_change("add", new, column, ""))
    for column in new.columns:
        source = old_column_name(matching, new, column)
        if source == "":
            continue
        change = alter_change(old.column(source), column, new, matching, backwards)
        if change.detail != "":
            changes.append(change)
    if key_differs:
        changes.append(key_change("add", new, new.key_columns()))
    if old.note != new.note:
        detail = note_difference(old.note, new.note)
        changes.append(Change("alter", "table", new.name, detail, new))


def index_change(action: str, table: Table, position: int) -> Change:
    name = table.indexes[position].name(table.name)
    change = Change(action, "index", name, "", table)
    change.index_position = position
    return change


def find_changes(old: Schema, new: Schema, matching: Matching) -> list[Change]:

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
            source = matching.tables[table.name]
            kept_table_changes(old.by_name[source], table, matching, backwards, changes)
    for table in new.tables:
        for position in range(len(table.indexes)):
            if table.indexes[position].identity(table.name) not in old_indexes:
                changes.append(index_change("add", table, position))
    dropped = [table for table in old.tables if table.name not in backwards.tables]
    order = adding_order(dropped)
    for position in range(len(order) - 1, -1, -1):
        changes.append(Change("drop", "table", order[position].name, "", order[position]))
    return changes


class Comparison:
    """Two schemas, what is the same in them, and the changes between them."""

    def __init__(self, old: Schema, new: Schema, matching: Matching):
        self.old = old
        self.new = new
        self.matching = matching
        self.changes = find_changes(old, new, matching)

    def reversed(self) -> "Comparison":
        """The way back."""
        return Comparison(self.new, self.old, self.matching.reversed())


def compare(old: Schema, new: Schema) -> Comparison:
    return Comparison(old, new, match_schemas(old, new))
