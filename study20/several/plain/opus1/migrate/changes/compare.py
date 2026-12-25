"""Works out the list of changes for a Matching."""

from changes.model import (
    AddColumn, AddIndex, AddTable, AlterColumn, DropColumn, DropIndex, DropTable,
    RenameColumn, RenameTable,
)
from errors import ImpossibleChange


def find_changes(matching):
    """Returns the changes from old to new in the order they are made."""
    _refuse_impossible(matching)
    old, new = matching.old, matching.new
    kept_old_names = set(matching.tables.values())
    old_indexes = set(old.indexes())
    new_indexes = set(new.indexes())
    added = [table for table in new.tables if table.name not in matching.tables]
    dropped = [table for table in old.tables if table.name not in kept_old_names]

    changes = [
        DropIndex(index)
        for index in old.indexes()
        if index.table in kept_old_names and index not in new_indexes
    ]
    changes += [
        RenameTable(before.name, after.name)
        for before, after in matching.kept_tables()
        if before.name != after.name
    ]
    changes += [AddTable(table) for table in _referred_first(added)]
    for before, after in matching.kept_tables():
        changes += _column_changes(matching, before, after, old_indexes)
    changes += [AddIndex(index) for index in new.indexes() if index not in old_indexes]
    changes += [DropTable(table) for table in reversed(_referred_first(dropped))]
    return changes


def _refuse_impossible(matching):
    for before, after in matching.kept_tables():
        if matching.columns[after.name].get(after.key.name) != before.key.name:
            raise ImpossibleChange(f"cannot change the key of {after.name}")
        for old, new in matching.kept_columns(before, after):
            if not matching.same_reference(old.reference, new.reference):
                raise ImpossibleChange(
                    f"cannot change the reference of {after.name}.{new.name}"
                )


def _referred_first(tables):
    """Orders tables so that each stands after those it refers to.

    Again and again takes the first table that refers to none of the others
    left; there are no circles.
    """
    left = list(tables)
    ordered = []
    while left:
        names = {table.name for table in left}
        table = next(table for table in left if not table.referred_tables() & names)
        left.remove(table)
        ordered.append(table)
    return ordered


def _column_changes(matching, before, after, old_indexes):
    kept = matching.kept_columns(before, after)
    kept_old_names = {old.name for old, _ in kept}
    kept_new_names = {new.name for _, new in kept}
    kept_indexes = [index for index in after.indexes if index in old_indexes]
    changes = [
        RenameColumn(after, old.name, new.name)
        for old, new in kept
        if old.name != new.name
    ]
    changes += [
        DropColumn(after, column)
        for column in before.columns
        if column.name not in kept_old_names
    ]
    changes += [
        AddColumn(after, column)
        for column in after.columns
        if column.name not in kept_new_names
    ]
    alterations = [AlterColumn(after, old, new, kept_indexes) for old, new in kept]
    return changes + [change for change in alterations if change.differs]
