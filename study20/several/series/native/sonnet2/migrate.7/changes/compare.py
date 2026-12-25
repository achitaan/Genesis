"""Works out the changes that lead from one schema to another."""

from changes.change import Change
from changes.differences import describe_differences, describe_note, same_reference
from changes.matching import Matching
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

    def is_kept(self, table: str) -> bool:
        """Whether the table of this new name is in both schemas."""
        return any(pair.new.name == table for pair in self.kept)

    def was_unique(self, table: str, columns: list[str]) -> bool:
        """Whether the old form of a kept table had a key or unique index
        over the same or renamed columns in the same order."""
        before = [self.matching.columns.get(table + "." + name, "") for name in columns]
        for pair in self.kept:
            if pair.new.name != table:
                continue
            old_sets = [pair.old.key_columns()]
            old_sets.extend([index.columns for index in pair.old.indexes if index.unique])
            for names in old_sets:
                if before == [pair.old.name + "." + name for name in names]:
                    return True
        return False

    def changes(self) -> list[Change]:
        """All changes in the order in which they are to be made."""
        result: list[Change] = []
        self._drop_indexes(result)
        self._rename_tables(result)
        self._add_tables(result)
        for pair in self.kept:
            self._rename_columns(pair, result)
            self._drop_key(pair, result)
            self._drop_columns(pair, result)
            self._add_columns(pair, result)
            self._alter_columns(pair, result)
            self._add_key(pair, result)
            self._alter_table(pair, result)
        self._add_indexes(result)
        self._drop_tables(result)
        return result

    def _old_column(self, pair: KeptTable, column: Column) -> Column | None:
        """The column of the old schema that a new one was, if it is kept."""
        full_name = self.matching.columns.get(pair.new.name + "." + column.name, "")
        if full_name == "":
            return None
        return pair.old.find(full_name.split(".")[1])

    def _new_name(self, pair: KeptTable, old_column: str) -> str:
        """The new name of a column of a kept table, or its old one."""
        way_forth = self.matching.reversed()
        full_name = way_forth.columns.get(pair.old.name + "." + old_column, "")
        if full_name == "":
            return old_column
        return full_name.split(".")[1]

    def _key_changed(self, pair: KeptTable) -> bool:
        new_name = pair.new.name + "."
        before = [self.matching.columns.get(new_name + name, "") for name in pair.new.key_columns()]
        return before != [pair.old.name + "." + name for name in pair.old.key_columns()]

    def _drop_key(self, pair: KeptTable, result: list[Change]) -> None:
        if self._key_changed(pair):
            columns = [self._new_name(pair, name) for name in pair.old.key_columns()]
            result.append(self._key_change("drop", pair, columns))

    def _add_key(self, pair: KeptTable, result: list[Change]) -> None:
        if self._key_changed(pair):
            change = self._key_change("add", pair, pair.new.key_columns())
            change.kept_indexes = self._kept_indexes(pair)
            result.append(change)

    def _key_change(self, action: str, pair: KeptTable, columns: list[str]) -> Change:
        change = Change(action, "key", pair.new.name, ", ".join(columns), pair.new)
        change.key_columns = columns
        return change

    def _alter_table(self, pair: KeptTable, result: list[Change]) -> None:
        if pair.old.note != pair.new.note:
            detail = describe_note(pair.old.note, pair.new.note)
            result.append(Change("alter", "table", pair.new.name, detail, pair.new))

    def _kept_indexes(self, pair: KeptTable) -> list[Index]:
        """The indexes of a table that are in both schemas."""
        old_indexes = self.old.index_identities()
        return [index for index in pair.new.indexes if index.identity() in old_indexes]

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
        old_key = pair.old.key_columns()
        for column in pair.old.columns:
            if column.name not in kept_names:
                change = self._column_change("drop", pair, column, "")
                change.in_old_key = column.name in old_key
                result.append(change)

    def _add_columns(self, pair: KeptTable, result: list[Change]) -> None:
        for column in pair.new.columns:
            if self._old_column(pair, column) is None:
                result.append(self._column_change("add", pair, column, ""))

    def _alter_columns(self, pair: KeptTable, result: list[Change]) -> None:
        kept_indexes = self._kept_indexes(pair)
        for column in pair.new.columns:
            before = self._old_column(pair, column)
            if before is None:
                continue
            detail = describe_differences(before, column, self.matching)
            if detail != "":
                change = self._column_change("alter", pair, column, detail)
                change.before = before
                change.kept_indexes = kept_indexes
                change.new_reference = not same_reference(before, column, self.matching)
                change.new_note = before.note != column.note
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
