"""Works out the list of changes from one schema to another."""

from changes.kinds import (
    AddColumn,
    AddIndex,
    AddTable,
    AlterColumn,
    Change,
    DropColumn,
    DropIndex,
    DropTable,
    RenameColumn,
    RenameTable,
    column_differences,
)
from changes.matching import Matching, match_schemas
from errors import ImpossibleChange
from schema.model import Column, Schema, Table


class KeptTable:
    """A table before and after, with its kept columns by their new names."""

    def __init__(self, old: Table, new: Table, columns: dict[str, str]) -> None:
        self.old = old
        self.new = new
        self.columns = columns

    def is_key_same(self) -> bool:
        """Whether the key has the same or renamed columns in the same form."""
        if self.old.has_key_line() != self.new.has_key_line():
            return False
        before = [self.columns.get(name, "") for name in self.new.key_columns()]
        return before == self.old.key_columns()

    def old_column(self, column: Column) -> Column | None:
        """What a column of the new form was, or None if it is added."""
        if column.name not in self.columns:
            return None
        return self.old.find_column(self.columns[column.name])


def _creation_order(tables: list[Table]) -> list[Table]:
    """The tables, each after those of them that it refers to."""
    waiting = list(tables)
    result: list[Table] = []
    while waiting:
        names = [table.name for table in waiting]
        for index, table in enumerate(waiting):
            targets = [column.reference_table for column in table.columns]
            if not any(name in names and name != table.name for name in targets):
                result.append(table)
                del waiting[index]
                break
    return result


class Planner:
    def __init__(self, old: Schema, new: Schema, matching: Matching) -> None:
        self.old = old
        self.new = new
        self.matching = matching
        self.kept: list[KeptTable] = []  # in NEW order
        for table in new.tables:
            if table.name in matching.tables:
                before = old.find_table(matching.tables[table.name])
                if before is not None:
                    self.kept.append(KeptTable(before, table, matching.columns[table.name]))

    def plan(self) -> list[Change]:
        for kept in self.kept:
            self._require_possible(kept)
        changes = self._dropped_indexes()
        for kept in self.kept:
            if kept.old.name != kept.new.name:
                changes.append(RenameTable(kept.old.name, kept.new.name))
        for table in _creation_order(self._added_tables()):
            changes.append(AddTable(table))
        for kept in self.kept:
            changes.extend(self._column_changes(kept))
        for table in self.new.tables:
            for index in table.indexes:
                if not self.old.has_index(index):
                    changes.append(AddIndex(index))
        for table in reversed(_creation_order(self._dropped_tables())):
            changes.append(DropTable(table.name))
        return changes

    def _added_tables(self) -> list[Table]:
        return [table for table in self.new.tables if table.name not in self.matching.tables]

    def _dropped_tables(self) -> list[Table]:
        kept_names = [kept.old.name for kept in self.kept]
        return [table for table in self.old.tables if table.name not in kept_names]

    def _require_possible(self, kept: KeptTable) -> None:
        table = kept.new
        if not kept.is_key_same():
            raise ImpossibleChange(f"cannot change the key of {table.name}")
        for column in table.columns:
            before = kept.old_column(column)
            if before is not None and not self._same_reference(before, column):
                raise ImpossibleChange(
                    f"cannot change the reference of {table.name}.{column.name}"
                )

    def _same_reference(self, before: Column, after: Column) -> bool:
        if not before.reference_table or not after.reference_table:
            return before.reference_table == after.reference_table
        if self.matching.tables.get(after.reference_table, "") != before.reference_table:
            return False
        columns = self.matching.columns[after.reference_table]
        return columns.get(after.reference_column, "") == before.reference_column

    def _dropped_indexes(self) -> list[Change]:
        dropped_names = [table.name for table in self._dropped_tables()]
        changes: list[Change] = []
        for table in self.old.tables:
            if table.name in dropped_names:
                continue
            for index in table.indexes:
                if not self.new.has_index(index):
                    changes.append(DropIndex(index))
        return changes

    def _column_changes(self, kept: KeptTable) -> list[Change]:
        table = kept.new
        renamed: list[Change] = []
        added: list[Change] = []
        altered: list[Change] = []
        kept_indexes = [index for index in table.indexes if self.old.has_index(index)]
        for column in table.columns:
            before = kept.old_column(column)
            if before is None:
                added.append(AddColumn(table.name, column))
                continue
            if before.name != column.name:
                renamed.append(RenameColumn(table.name, before.name, column.name))
            if column_differences(before, column):
                altered.append(AlterColumn(table, before, column, kept_indexes))
        kept_names = list(kept.columns.values())
        dropped: list[Change] = []
        for column in kept.old.columns:
            if column.name not in kept_names:
                dropped.append(DropColumn(table.name, column.name))
        return renamed + dropped + added + altered


def plan_changes(old: Schema, new: Schema) -> list[Change]:
    """The changes from OLD to NEW."""
    return Planner(old, new, match_schemas(old, new)).plan()


def plan_way_back(old: Schema, new: Schema) -> list[Change]:
    """The changes from NEW to OLD, where the same things are renamed."""
    return Planner(new, old, match_schemas(old, new).reversed()).plan()
