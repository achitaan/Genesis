"""Works out the changes that lead from one schema to another."""

from changes.change import Change
from changes.matching import Matching
from errors import ImpossibleChange
from schema.model import Column, Index, Schema, Table


class KeptTable:
    """A table that is in both schemas, perhaps under another name."""

    def __init__(self, old: Table, new: Table) -> None:
        self.old = old
        self.new = new


class Comparison:
    def __init__(self, old: Schema, new: Schema, matching: Matching) -> None:
        self.old = old
        self.new = new
        self.matching = matching
        self.kept: list[KeptTable] = []
        for table in new.tables:
            if table.name in matching.tables:
                old_table = old.find(matching.tables[table.name])
                if old_table is not None:
                    self.kept.append(KeptTable(old_table, table))

    def changes(self) -> list[Change]:
        """All changes in the order in which they are to be made."""
        for pair in self.kept:
            self._check_possible(pair)
        result: list[Change] = []
        self._drop_indexes(result)
        self._rename_tables(result)
        self._add_tables(result)
        for pair in self.kept:
            self._rename_columns(pair, result)
            self._drop_columns(pair, result)
            self._add_columns(pair, result)
            self._alter_columns(pair, result)
        self._add_indexes(result)
        self._drop_tables(result)
        return result

    def _old_column(self, pair: KeptTable, column: Column) -> Column | None:
        """The column of the old schema that a new one was, if it is kept."""
        full_name = self.matching.columns.get(pair.new.name + "." + column.name, "")
        if full_name == "":
            return None
        return pair.old.find(full_name.split(".")[1])

    def _check_possible(self, pair: KeptTable) -> None:
        name = pair.new.name
        if not self._same_key(pair):
            raise ImpossibleChange("cannot change the key of " + name)
        for column in pair.new.columns:
            before = self._old_column(pair, column)
            if before is not None and not self._same_reference(before, column):
                raise ImpossibleChange(f"cannot change the reference of {name}.{column.name}")

    def _same_key(self, pair: KeptTable) -> bool:
        """The same or renamed columns in the same order and the same form."""
        if len(pair.old.key_lines) != len(pair.new.key_lines):
            return False
        new_name = pair.new.name + "."
        before = [self.matching.columns.get(new_name + name, "") for name in pair.new.key_columns()]
        return before == [pair.old.name + "." + name for name in pair.old.key_columns()]

    def _same_reference(self, before: Column, after: Column) -> bool:
        old = before.reference
        new = after.reference
        if old is None or new is None:
            return old is None and new is None
        target = self.matching.columns.get(new.table + "." + new.column, "")
        return target == old.table + "." + old.column

    def _drop_indexes(self, result: list[Change]) -> None:
        kept_names = {pair.old.name for pair in self.kept}
        remaining = self.new.index_identities()
        for table in self.old.tables:
            if table.name not in kept_names:
                continue
            for index in table.indexes:
                if index.identity() not in remaining:
                    change = Change("drop", "index", index.name(), "", table)
                    change.index = index
                    result.append(change)

    def _rename_tables(self, result: list[Change]) -> None:
        for pair in self.kept:
            if pair.old.name != pair.new.name:
                result.append(Change("rename", "table", pair.old.name, pair.new.name, pair.new))

    def _add_tables(self, result: list[Change]) -> None:
        added = [table for table in self.new.tables if table.name not in self.matching.tables]
        for table in creation_order(added):
            result.append(Change("add", "table", table.name, "", table))

    def _drop_tables(self, result: list[Change]) -> None:
        kept_names = {pair.old.name for pair in self.kept}
        dropped = [table for table in self.old.tables if table.name not in kept_names]
        order = creation_order(dropped)
        order.reverse()
        for table in order:
            result.append(Change("drop", "table", table.name, "", table))

    def _rename_columns(self, pair: KeptTable, result: list[Change]) -> None:
        for column in pair.new.columns:
            before = self._old_column(pair, column)
            if before is not None and before.name != column.name:
                old_name = pair.new.name + "." + before.name
                result.append(Change("rename", "column", old_name, column.name, pair.new))

    def _drop_columns(self, pair: KeptTable, result: list[Change]) -> None:
        kept_names: set[str] = set()
        for column in pair.new.columns:
            before = self._old_column(pair, column)
            if before is not None:
                kept_names.add(before.name)
        for column in pair.old.columns:
            if column.name not in kept_names:
                result.append(self._column_change("drop", pair, column, ""))

    def _add_columns(self, pair: KeptTable, result: list[Change]) -> None:
        for column in pair.new.columns:
            if self._old_column(pair, column) is None:
                result.append(self._column_change("add", pair, column, ""))

    def _alter_columns(self, pair: KeptTable, result: list[Change]) -> None:
        old_indexes = self.old.index_identities()
        kept_indexes = [index for index in pair.new.indexes if index.identity() in old_indexes]
        for column in pair.new.columns:
            before = self._old_column(pair, column)
            if before is None:
                continue
            detail = describe_differences(before, column)
            if detail != "":
                change = self._column_change("alter", pair, column, detail)
                change.before = before
                change.kept_indexes = kept_indexes
                result.append(change)

    def _column_change(self, action: str, pair: KeptTable, column: Column, detail: str) -> Change:
        change = Change(action, "column", pair.new.name + "." + column.name, detail, pair.new)
        change.column = column
        return change

    def _add_indexes(self, result: list[Change]) -> None:
        existing = self.old.index_identities()
        for table in self.new.tables:
            for index in table.indexes:
                if index.identity() not in existing:
                    change = Change("add", "index", index.name(), "", table)
                    change.index = index
                    result.append(change)


def creation_order(tables: list[Table]) -> list[Table]:
    """Again and again the first table that refers to none of the others left."""
    waiting = list(tables)
    result: list[Table] = []
    while waiting:
        names = {table.name for table in waiting}
        chosen = 0
        while any(name in names for name in waiting[chosen].referred_tables()):
            chosen += 1
        result.append(waiting.pop(chosen))
    return result


def describe_differences(before: Column, after: Column) -> str:
    """What an alter changes, or an empty text if nothing differs."""
    parts: list[str] = []
    if before.type != after.type:
        parts.append(f"type {before.type} -> {after.type}")
    if before.null != after.null:
        parts.append("null -> not null" if before.null else "not null -> null")
    if before.default != after.default:
        parts.append(f"default {before.default or 'none'} -> {after.default or 'none'}")
    return "; ".join(parts)
