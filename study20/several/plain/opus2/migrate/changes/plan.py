"""The changes that lead from one schema to another, in the order they are made."""

from changes.model import (
    AddColumn, AddIndex, AddTable, AlterColumn, DropColumn, DropIndex, DropTable, RenameColumn,
    RenameTable,
)


class ImpossibleChange(Exception):
    """The schemas differ in something that cannot be changed."""


def plan_changes(match):
    """All changes from the old to the new schema of a SchemaMatch."""
    _check_possible(match)
    old_indexes, new_indexes = _indexes(match.old), _indexes(match.new)
    kept_tables = match.kept_tables()
    kept_old_names = {table.old.name for table in kept_tables}

    changes = [
        DropIndex(index)
        for index in old_indexes
        if index.table in kept_old_names and index not in new_indexes
    ]
    changes += [
        RenameTable(table.old.name, table.new.name)
        for table in kept_tables
        if table.old.name != table.new.name
    ]
    changes += [AddTable(table) for table in _creation_order(match.added_tables())]
    for table in kept_tables:
        changes += _column_changes(table)
    changes += [AddIndex(index) for index in new_indexes if index not in old_indexes]
    changes += [DropTable(table) for table in reversed(_creation_order(match.dropped_tables()))]
    return changes


def _check_possible(match):
    for table in match.kept_tables():
        if table.old_names.get(table.new.key.name) != table.old.key.name:
            raise ImpossibleChange(f"cannot change the key of {table.new.name}")
        for column in table.new.columns:
            if column.name not in table.old_names:
                continue
            old_reference = table.old.column(table.old_names[column.name]).reference
            if not _same_reference(match, old_reference, column.reference):
                raise ImpossibleChange(f"cannot change the reference of {table.new.name}.{column.name}")


def _same_reference(match, old, new):
    if old is None or new is None:
        return old is new
    return match.old_reference(new) == old


def _indexes(schema):
    """All indexes in the order of the schema (as the keys of a dict, to find them fast)."""
    return dict.fromkeys(index for table in schema.tables for index in table.indexes)


def _creation_order(tables):
    """Always next the first table that refers to no other one that is still missing."""
    waiting = {table.name: table for table in tables}
    order = []
    while waiting:
        table = next(table for table in waiting.values() if not _refers_to_any(table, waiting))
        order.append(waiting.pop(table.name))
    return order


def _refers_to_any(table, others):
    return any(
        column.reference and column.reference.table != table.name and column.reference.table in others
        for column in table.columns
    )


def _column_changes(match):
    """The changes of the columns of a kept table."""
    old, new = match.old, match.new
    kept = [column for column in new.columns if column.name in match.old_names]
    kept_old_names = set(match.old_names.values())

    changes = [
        RenameColumn(new, match.old_names[column.name], column.name)
        for column in kept
        if match.old_names[column.name] != column.name
    ]
    changes += [DropColumn(new, column) for column in old.columns if column.name not in kept_old_names]
    changes += [AddColumn(new, column) for column in new.columns if column.name not in match.old_names]
    alterations = [AlterColumn(new, column, old.column(match.old_names[column.name])) for column in kept]
    changes += [change for change in alterations if change.is_needed]
    return changes
