"""Works out the list of changes from one schema to another."""

from changes.kinds import (
    AddColumn,
    AddIndex,
    AddKey,
    AddTable,
    AlterColumn,
    AlterTable,
    Change,
    DropColumn,
    DropIndex,
    DropKey,
    DropTable,
    RenameColumn,
    RenameTable,
    column_differences,
)
from changes.matching import Matching, match_schemas
from schema.model import Column, Schema, Table


class KeptTable:
    """A table before and after, with its kept columns by their new names."""

    def __init__(self, old: Table, new: Table, columns: dict[str, str]) -> None:
        self.old = old
        self.new = new
        self.columns = columns

    def old_key(self) -> list[str]:
        """The columns of the old key, by their new names if they are kept."""
        new_names = {old_name: name for name, old_name in self.columns.items()}
        return [new_names.get(name, name) for name in self.old.key_columns()]

    def had_unique_rows(self, names: list[str]) -> bool:
        """Whether the old form had a key or unique index over these columns of the new one."""
        before = [self.columns.get(name, "") for name in names]
        if before == self.old.key_columns():
            return True
        return any(index.is_unique and index.columns == before for index in self.old.indexes)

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
        changes = self._dropped_indexes()
        for kept in self.kept:
            if kept.old.name != kept.new.name:
                changes.append(RenameTable(kept.old.name, kept.new.name))
        for table in _creation_order(self._added_tables()):
            changes.append(AddTable(table))
        for kept in self.kept:
            changes.extend(self._column_changes(kept))
        changes.extend(self._added_indexes())
        for table in reversed(_creation_order(self._dropped_tables())):
            changes.append(DropTable(table.name))
        return changes

    def _added_indexes(self) -> list[Change]:
        kept_by_name = {kept.new.name: kept for kept in self.kept}
        changes: list[Change] = []
        for table in self.new.tables:
            for index in table.indexes:
                if self.old.has_index(index):
                    continue
                may_meet_equal_rows = False
                if index.is_unique and table.name in kept_by_name:
                    kept = kept_by_name[table.name]
                    may_meet_equal_rows = not kept.had_unique_rows(index.columns)
                changes.append(AddIndex(index, may_meet_equal_rows))
        return changes

    def _added_tables(self) -> list[Table]:
        return [table for table in self.new.tables if table.name not in self.matching.tables]

    def _dropped_tables(self) -> list[Table]:
        kept_names = [kept.old.name for kept in self.kept]
        return [table for table in self.old.tables if table.name not in kept_names]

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
            old_reference = self.matching.reference(before)
            if column_differences(before, column, old_reference):
                altered.append(AlterColumn(table, before, column, old_reference, kept_indexes))
        kept_names = list(kept.columns.values())
        old_key_names = kept.old.key_columns()
        dropped: list[Change] = []
        for column in kept.old.columns:
            if column.name not in kept_names:
                was_in_key = column.name in old_key_names
                dropped.append(DropColumn(table.name, column.name, was_in_key))
        old_key = kept.old_key()
        if old_key != table.key_columns():
            dropped.insert(0, DropKey(table.name, old_key))
            altered.append(AddKey(table, kept_indexes, not kept.had_unique_rows(table.key_columns())))
        if kept.old.note != table.note:
            altered.append(AlterTable(table, kept.old.note))
        return renamed + dropped + added + altered


def plan_changes(old: Schema, new: Schema) -> list[Change]:
    """The changes from OLD to NEW."""
    return Planner(old, new, match_schemas(old, new)).plan()


def plan_way_back(old: Schema, new: Schema) -> list[Change]:
    """The changes from NEW to OLD, where the same things are renamed."""
    return Planner(new, old, match_schemas(old, new).reversed()).plan()
