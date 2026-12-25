"""The changes that lead from one schema to another, in order."""
from dataclasses import dataclass

from .errors import ImpossibleChange
from .model import Column, Index, Table


@dataclass
class Change:
    action: str  # add, drop, rename or alter
    what: str  # table, column or index
    table: Table  # the table it happens to, in the form that has the object
    column: Column = None  # the column (new form when altering)
    index: Index = None
    old_name: str = None  # for renames
    differences: tuple = ()  # (attribute, old, new) for alter
    kept_indexes: tuple = ()  # indexes of the table found in both schemas

    @property
    def name(self):
        if self.what == "index":
            return self.index.name
        if self.what == "table":
            return self.old_name or self.table.name
        return "%s.%s" % (self.table.name, self.old_name or self.column.name)

    @property
    def detail(self):
        if self.action == "rename":
            return (self.table if self.what == "table" else self.column).name
        return "; ".join(_describe(*d) for d in self.differences)


def _describe(attribute, old, new):
    if attribute == "null":
        words = {True: "null", False: "not null"}
        return "%s -> %s" % (words[old], words[new])
    return "%s %s -> %s" % (attribute, "none" if old is None else old,
                            "none" if new is None else new)


def creation_order(tables):
    """Again and again the first table referring to none still to be added."""
    waiting = list(tables)
    order = []
    while waiting:
        names = {t.name for t in waiting}
        for position, table in enumerate(waiting):
            if not any(c.ref and c.ref[0] != table.name and c.ref[0] in names
                       for c in table.columns):
                break
        order.append(waiting.pop(position))
    return order


def _check_possible(old, new, matching):
    back = matching.inverted()
    for table in new.tables:
        if table.name not in back.tables:
            continue
        before = old.table(back.tables[table.name])
        pairs = matching.columns[before.name]
        if pairs.get(before.key.name) != table.key.name:
            raise ImpossibleChange("cannot change the key of " + table.name)
        old_names = back.columns[table.name]
        for column in table.columns:
            if column.name not in old_names:
                continue
            ref = before.column(old_names[column.name]).ref
            if ref:
                # None stands for a target that is not kept
                ref = (matching.tables.get(ref[0]),
                       matching.columns.get(ref[0], {}).get(ref[1]))
            if ref != column.ref:
                raise ImpossibleChange(
                    "cannot change the reference of %s.%s"
                    % (table.name, column.name))


def _column_changes(before, after, pairs, new_indexes):
    old_names = {new: old for old, new in pairs.items()}
    for column in after.columns:
        was = old_names.get(column.name)
        if was is not None and was != column.name:
            yield Change("rename", "column", after, column, old_name=was)
    for column in before.columns:
        if column.name not in pairs:
            # named after the table's new name
            yield Change("drop", "column", after, column)
    for column in after.columns:
        if column.name not in old_names:
            yield Change("add", "column", after, column)
    kept = tuple(i for i in after.indexes if i.identity in new_indexes)
    for column in after.columns:
        if column.name not in old_names:
            continue
        previous = before.column(old_names[column.name])
        differences = tuple(
            (attribute, getattr(previous, attribute),
             getattr(column, attribute))
            for attribute in ("type", "null", "default")
            if getattr(previous, attribute) != getattr(column, attribute))
        if differences:
            yield Change("alter", "column", after, column,
                         differences=differences, kept_indexes=kept)


def changes(old, new, matching):
    _check_possible(old, new, matching)
    back = matching.inverted()
    old_indexes = {i.identity for i in old.indexes()}
    new_indexes = {i.identity for i in new.indexes()}
    result = []

    for table in old.tables:
        if table.name in matching.tables:
            result += [Change("drop", "index", table, index=i)
                       for i in table.indexes if i.identity not in new_indexes]
    for table in new.tables:
        was = back.tables.get(table.name)
        if was is not None and was != table.name:
            result.append(Change("rename", "table", table, old_name=was))
    added = [t for t in new.tables if t.name not in back.tables]
    result += [Change("add", "table", t) for t in creation_order(added)]
    for table in new.tables:
        was = back.tables.get(table.name)
        if was is not None:
            result += _column_changes(
                old.table(was), table, matching.columns[was],
                old_indexes & new_indexes)
    for table in new.tables:
        result += [Change("add", "index", table, index=i)
                   for i in table.indexes if i.identity not in old_indexes]
    dropped = [t for t in old.tables if t.name not in matching.tables]
    result += [Change("drop", "table", t)
               for t in reversed(creation_order(dropped))]
    return result
