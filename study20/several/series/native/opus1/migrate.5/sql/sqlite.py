"""SQL for SQLite, which cannot alter columns: it builds tables anew."""

from changes.kinds import MISSING, AddKey, AlterColumn, DropColumn
from schema.model import Index, Table
from sql.dialects import SQLITE
from sql.writer import SqlWriter


class SqliteWriter(SqlWriter):
    def __init__(self) -> None:
        super().__init__(SQLITE)
        self.rebuilt_tables: set[str] = set()

    def drop_key(self, table_name: str) -> list[str]:
        return []  # the table is built anew

    def add_key(self, change: AddKey) -> list[str]:
        return self._rebuild_once(change.table, change.kept_indexes)

    def drop_column(self, change: DropColumn) -> list[str]:
        if change.was_in_key:
            return []  # the table is built anew
        return super().drop_column(change)

    def alter_column(self, change: AlterColumn) -> list[str]:
        lines: list[str] = []
        if change.is_note_changed():
            lines.append(f"-- note of {change.name}: {change.new.note or MISSING}")
        if change.is_definition_changed() or change.is_reference_changed():
            lines.extend(self._rebuild_once(change.table, change.kept_indexes))
        return lines

    def alter_table_note(self, table: Table) -> list[str]:
        return [f"-- note of {table.name}: {table.note or MISSING}"]

    def _rebuild_once(self, table: Table, kept_indexes: list[Index]) -> list[str]:
        """Builds a table anew, unless that has been done already."""
        if table.name in self.rebuilt_tables:
            return []
        self.rebuilt_tables.add(table.name)
        new_name = f"new_{table.name}"
        columns = self.quoted_list([column.name for column in table.columns])
        old_table = self.quote(table.name)
        lines = self.create_table(table, new_name)
        lines.append(
            f"INSERT INTO {self.quote(new_name)} ({columns}) SELECT {columns} FROM {old_table};"
        )
        lines.append(self.drop_table(table.name))
        lines.append(self.rename_table(new_name, table.name))
        for index in kept_indexes:
            lines.append(self.create_index(index))
        return lines
