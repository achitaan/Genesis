"""Works out the changes from one schema to another."""
from changes.change import Change
from changes.matching import Matching
from changes.order import adding_order
from schema.model import Column, Schema, Table


class Impossible(Exception):
    """A change that cannot be made."""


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
    if len(old.key_lines) != len(new.key_lines):
        return False
    sources = [old_column_name(matching, new, new.column(name)) for name in new.key_columns()]
    return sources == old.key_columns()


def check_possible(old: Schema, new: Schema, matching: Matching) -> None:
    for table in new.tables:
        if table.name not in matching.tables:
            continue
        before = old.by_name[matching.tables[table.name]]
        if not same_key(matching, before, table):
            raise Impossible("cannot change the key of " + table.name)
        for column in table.columns:
            source = old_column_name(matching, table, column)
            if source != "" and not same_reference(matching, before.column(source), column):
                raise Impossible("cannot change the reference of " + table.name
                                 + "." + column.name)


def differences(old: Column, new: Column) -> str:
    parts: list[str] = []
    if old.kind != new.kind:
        parts.append("type " + old.kind + " -> " + new.kind)
    if old.null != new.null:
        parts.append("null -> not null" if old.null else "not null -> null")
    if old.default != new.default:
        before = old.default if old.default != "" else "none"
        after = new.default if new.default != "" else "none"
        parts.append("default " + before + " -> " + after)
    return "; ".join(parts)


def column_change(action: str, table: Table, column: Column, detail: str) -> Change:
    change = Change(action, "column", table.name + "." + column.name, detail, table)
    change.column = column
    return change


def column_changes(old: Table, new: Table, matching: Matching,
                   changes: list[Change]) -> None:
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
    for column in old.columns:
        if column.name not in kept:
            changes.append(column_change("drop", new, column, ""))
    for column in new.columns:
        if old_column_name(matching, new, column) == "":
            changes.append(column_change("add", new, column, ""))
    for column in new.columns:
        source = old_column_name(matching, new, column)
        if source == "":
            continue
        previous = old.column(source)
        detail = differences(previous, column)
        if detail != "":
            change = column_change("alter", new, column, detail)
            change.previous = previous
            changes.append(change)


def index_change(action: str, table: Table, position: int) -> Change:
    name = table.indexes[position].name(table.name)
    change = Change(action, "index", name, "", table)
    change.index_position = position
    return change


def compare(old: Schema, new: Schema, matching: Matching) -> list[Change]:
    check_possible(old, new, matching)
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
            column_changes(old.by_name[matching.tables[table.name]], table, matching, changes)
    for table in new.tables:
        for position in range(len(table.indexes)):
            if table.indexes[position].identity(table.name) not in old_indexes:
                changes.append(index_change("add", table, position))
    dropped = [table for table in old.tables if table.name not in backwards.tables]
    order = adding_order(dropped)
    for position in range(len(order) - 1, -1, -1):
        changes.append(Change("drop", "table", order[position].name, "", order[position]))
    return changes
