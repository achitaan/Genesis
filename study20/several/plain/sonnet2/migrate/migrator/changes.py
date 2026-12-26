"""The list of changes that leads from the old schema to the new one."""
from dataclasses import dataclass
from typing import Any, Optional

from .errors import Impossible
from .schema.model import Column, Table


@dataclass
class Change:
    action: str  # add, drop, rename, alter
    what: str  # table, column, index
    name: str  # as printed: table, table.column or index name
    detail: str = ""
    table: Optional[Table] = None  # the table the change is made to
    item: Any = None  # the Column or Index concerned
    before: Optional[Column] = None  # for alter


def list_changes(comparison):
    _check_possible(comparison)
    return [
        *_dropped_indexes(comparison),
        *_renamed_tables(comparison),
        *_added_tables(comparison),
        *_column_changes(comparison),
        *_added_indexes(comparison),
        *_dropped_tables(comparison),
    ]


def _same_reference(comparison, before, after):
    if before is None or after is None:
        return before is after
    return (comparison.tables.get(after.table) == before.table
            and comparison.columns[after.table].get(after.column) == before.column)


def _kept_tables(comparison):
    """(old table, new table) for each kept table, in new order."""
    return [(comparison.old.table(comparison.tables[table.name]), table)
            for table in comparison.new.tables if table.name in comparison.tables]


def _check_possible(comparison):
    for old, new in _kept_tables(comparison):
        columns = comparison.columns[new.name]
        if columns.get(new.key.name) != old.key.name:
            raise Impossible(f"cannot change the key of {new.name}")
        for column in new.columns:
            if column.name not in columns:
                continue
            before = old.column(columns[column.name])
            if not _same_reference(comparison, before.reference, column.reference):
                raise Impossible(
                    f"cannot change the reference of {new.name}.{column.name}")


def _dropped_indexes(comparison):
    kept = set(comparison.tables.values())
    remaining = set(comparison.new.indexes())
    return [Change("drop", "index", index.name, table=table, item=index)
            for table in comparison.old.tables if table.name in kept
            for index in table.indexes if index not in remaining]


def _renamed_tables(comparison):
    return [Change("rename", "table", old.name, new.name, table=new)
            for old, new in _kept_tables(comparison) if old.name != new.name]


def _creation_order(tables):
    """Again and again the first table that refers to no other one still to come."""
    pending = list(tables)
    order = []
    while pending:
        names = {table.name for table in pending}
        ready = next(
            table for table in pending
            if not any(c.reference and c.reference.table != table.name
                       and c.reference.table in names for c in table.columns))
        pending.remove(ready)
        order.append(ready)
    return order


def _added_tables(comparison):
    added = [t for t in comparison.new.tables if t.name not in comparison.tables]
    return [Change("add", "table", table.name, table=table)
            for table in _creation_order(added)]


def _dropped_tables(comparison):
    kept = set(comparison.tables.values())
    dropped = [t for t in comparison.old.tables if t.name not in kept]
    return [Change("drop", "table", table.name, table=table)
            for table in reversed(_creation_order(dropped))]


def _column_changes(comparison):
    changes = []
    for old, new in _kept_tables(comparison):
        matches = comparison.columns[new.name]
        kept = set(matches.values())

        def change(action, column, name=None, **more):
            return Change(action, "column", f"{new.name}.{name or column.name}",
                          table=new, item=column, **more)

        pairs = [(old.column(matches[c.name]), c) for c in new.columns if c.name in matches]
        changes += [change("rename", after, before.name, detail=after.name,
                           before=before)
                    for before, after in pairs if before.name != after.name]
        changes += [change("drop", c) for c in old.columns if c.name not in kept]
        changes += [change("add", c) for c in new.columns if c.name not in matches]
        for before, after in pairs:
            differences = describe_alteration(before, after)
            if differences:
                changes.append(change("alter", after, detail=differences,
                                      before=before))
    return changes


def describe_alteration(before, after):
    """What differs in type, null and default; "" if nothing does."""
    parts = []
    if before.type != after.type:
        parts.append(f"type {before.type} -> {after.type}")
    if before.null != after.null:
        words = {True: "null", False: "not null"}
        parts.append(f"{words[before.null]} -> {words[after.null]}")
    if before.default != after.default:
        parts.append(f"default {before.default or 'none'} -> {after.default or 'none'}")
    return "; ".join(parts)


def _added_indexes(comparison):
    existing = set(comparison.old.indexes())
    return [Change("add", "index", index.name, table=table, item=index)
            for table in comparison.new.tables
            for index in table.indexes if index not in existing]
