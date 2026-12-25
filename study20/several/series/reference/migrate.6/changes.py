"""The list of changes that turns one schema into another."""

from dataclasses import dataclass, replace

from model import by_dependence

ADD, DROP, RENAME, ALTER = "add", "drop", "rename", "alter"


@dataclass
class Change:
    action: str
    what: str              # table, column, index or key
    name: str
    table: object          # the Table concerned, in its old form for drops
    item: object = None    # the Column or Index
    old: object = None     # the former Column or Table of an alteration
    detail: str = ""
    unlike: bool = False   # new key or unique index: rows of a kept table may be equal in it

    def differs(self, *names):
        """Whether an altered item has other values for one of these attributes."""
        return any(getattr(self.old, name) != getattr(self.item, name) for name in names)


@dataclass
class Renames:
    """Former names of renamed things only."""
    tables: dict           # new table -> old table
    columns: dict          # (new table, new column) -> old column

    def old_table(self, name):
        return self.tables.get(name, name)

    def old_column(self, table, name):
        return self.columns.get((table, name), name)

    def old_place(self, place):
        return place and (self.old_table(place[0]), self.old_column(*place))

    def reversed(self):
        tables = {old: new for new, old in self.tables.items()}
        columns = {(self.old_table(table), old): new
                   for (table, new), old in self.columns.items()}
        return Renames(tables, columns)


def _claims(old_names, new_items):
    """{new name: old name} for each `was` that really is a renaming."""
    new_names = {item.name for item in new_items}
    found = {}
    for item in new_items:
        free = item.was in old_names and item.was not in new_names and item.was not in found.values()
        if free and item.name not in old_names:
            found[item.name] = item.was
    return found


def find_renames(old, new):
    renames = Renames(_claims({table.name for table in old.tables}, new.tables), {})
    for table in new.tables:
        before = old.table(renames.old_table(table.name))
        if before:
            claims = _claims({column.name for column in before.columns}, table.columns)
            renames.columns.update({(table.name, name): was for name, was in claims.items()})
    return renames


def _note_change(former, item):
    return f"note {former.note or 'none'} -> {item.note or 'none'}"


def _alteration(former, column):
    def null(one):
        return "null" if one.null else "not null"

    parts = []
    if former.type != column.type:
        parts.append(f"type {former.type} -> {column.type}")
    if former.null != column.null:
        parts.append(f"{null(former)} -> {null(column)}")
    if former.default != column.default:
        parts.append(f"default {former.default or 'none'} -> {column.default or 'none'}")
    if former.reference != column.reference:
        old, new = (".".join(one.reference) if one.reference else "none" for one in (former, column))
        parts.append(f"reference {old} -> {new}")
    if former.note != column.note:
        parts.append(_note_change(former, column))
    return "; ".join(parts)


def _may_be_equal(before, after, columns, renames):
    """Whether rows of the old form can be equal in columns of the new one."""
    former = [renames.old_column(after.name, name) for name in columns]
    return former not in [before.key()] + [i.columns for i in before.indexes if i.unique]


def _column_changes(before, after, renames):
    renamed, added, altered, kept = [], [], [], set()
    back = renames.reversed()
    for column in after.columns:
        name = f"{after.name}.{column.name}"
        was = renames.old_column(after.name, column.name)
        former = before.column(was)
        if former is None:
            added.append(Change(ADD, "column", name, after, column))
            continue
        kept.add(was)
        former = replace(former, reference=back.old_place(former.reference))
        if was != column.name:
            renamed.append(Change(RENAME, "column", f"{after.name}.{was}", after, column, former,
                                  column.name))
        detail = _alteration(former, column)
        if detail:
            altered.append(Change(ALTER, "column", name, after, column, former, detail))
    dropped = [Change(DROP, "column", f"{after.name}.{column.name}", after, column)
               for column in before.columns if column.name not in kept]
    old_key, new_key = [back.old_column(before.name, name) for name in before.key()], after.key()
    if [renames.old_column(after.name, name) for name in new_key] == before.key():
        return renamed + dropped + added + altered
    unlike = _may_be_equal(before, after, new_key, renames)
    return [*renamed, Change(DROP, "key", after.name, after, old_key, detail=", ".join(old_key)),
            *dropped, *added, *altered,
            Change(ADD, "key", after.name, after, new_key, detail=", ".join(new_key),
                   unlike=unlike)]


def compare(old, new, renames):
    """All changes, in the order in which they have to be made."""
    pairs = [(old.table(renames.old_table(table.name)), table) for table in new.tables]
    kept = {before.name: after for before, after in pairs if before}
    changes = []
    for before in old.tables:
        after = kept.get(before.name)
        changes += [Change(DROP, "index", index.name, before, index) for index in before.indexes
                    if after and not after.has_index(index)]
    changes += [Change(RENAME, "table", before.name, after, detail=after.name)
                for before, after in pairs if before and before.name != after.name]
    fresh = [after for before, after in pairs if not before]
    changes += [Change(ADD, "table", table.name, table) for table in by_dependence(fresh)]
    for before, after in pairs:
        if before:
            changes += _column_changes(before, after, renames)
            if before.note != after.note:
                changes.append(Change(ALTER, "table", after.name, after, after, before,
                                      _note_change(before, after)))
    for before, after in pairs:
        changes += [Change(ADD, "index", index.name, after, index,
                           unlike=bool(before) and index.unique
                           and _may_be_equal(before, after, index.columns, renames))
                    for index in after.indexes if not (before and before.has_index(index))]
    gone = [table for table in old.tables if table.name not in kept]
    changes += [Change(DROP, "table", table.name, table) for table in by_dependence(gone)[::-1]]
    return changes
