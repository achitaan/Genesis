"""Works out the list of changes from one schema to another."""

from dataclasses import replace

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

    def old_column(self, column: Column) -> Column | None:
        """What a column of the new form was, or None if it is added."""
        if column.name not in self.columns:
            return None
        return self.old.find_column(self.columns[column.name])

    def _old_names(self, names: list[str]) -> list[str]:
        """What columns of the new form were called; added ones lead to an empty name."""
        return [self.columns.get(name, "") for name in names]

    def has_new_key(self) -> bool:
        return self._old_names(self.new.key()) != self.old.key()

    def was_unique(self, names: list[str]) -> bool:
        """Whether the old form kept rows from being equal in these new columns."""
        rules = [index.columns for index in self.old.indexes if index.is_unique]
        return self._old_names(names) in [self.old.key(), *rules]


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
        self.new_names = matching.reversed()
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

    def _added_tables(self) -> list[Table]:
        return [table for table in self.new.tables if table.name not in self.matching.tables]

    def _dropped_tables(self) -> list[Table]:
        kept_names = [kept.old.name for kept in self.kept]
        return [table for table in self.old.tables if table.name not in kept_names]

    def _with_new_names(self, column: Column) -> Column:
        """A column of OLD that refers to what its goal is called in NEW, if it is kept."""
        table_name = self.new_names.tables.get(column.reference_table)
        if table_name is None:
            return column
        names = self.new_names.columns[column.reference_table]
        column_name = names.get(column.reference_column, column.reference_column)
        return replace(column, reference_table=table_name, reference_column=column_name)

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

    def _added_indexes(self) -> list[Change]:
        kept_tables = {kept.new.name: kept for kept in self.kept}
        changes: list[Change] = []
        for table in self.new.tables:
            kept = kept_tables.get(table.name)
            for index in table.indexes:
                if not self.old.has_index(index):
                    is_new_rule = (
                        index.is_unique
                        and kept is not None
                        and not kept.was_unique(index.columns)
                    )
                    changes.append(AddIndex(index, is_new_rule))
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
            before = self._with_new_names(before)
            if column_differences(before, column):
                altered.append(AlterColumn(table, before, column, kept_indexes))
        kept_names = list(kept.columns.values())
        old_key = kept.old.key()
        dropped: list[Change] = []
        for column in kept.old.columns:
            if column.name not in kept_names:
                dropped.append(DropColumn(table.name, column.name, column.name in old_key))
        noted: list[Change] = []
        if kept.old.note != table.note:
            noted.append(AlterTable(kept.old.note, table))
        if not kept.has_new_key():
            return renamed + dropped + added + altered + noted
        new_names = {old_name: new_name for new_name, old_name in kept.columns.items()}
        drop_key = DropKey(table.name, [new_names.get(name, name) for name in old_key])
        add_key = AddKey(table, kept_indexes, not kept.was_unique(table.key()))
        return renamed + [drop_key] + dropped + added + altered + [add_key] + noted


def plan_changes(old: Schema, new: Schema) -> list[Change]:
    """The changes from OLD to NEW."""
    return Planner(old, new, match_schemas(old, new)).plan()


def plan_way_back(old: Schema, new: Schema) -> list[Change]:
    """The changes from NEW to OLD, where the same things are renamed."""
    return Planner(new, old, match_schemas(old, new).reversed()).plan()
