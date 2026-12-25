"""SQL for PostgreSQL."""

from changes.kinds import AddColumn, AlterColumn
from schema.model import Table
from sql.dialects import POSTGRES, default_value, type_name
from sql.writer import SqlWriter


class PostgresWriter(SqlWriter):
    def __init__(self) -> None:
        super().__init__(POSTGRES)

    def drop_key(self, table_name: str) -> list[str]:
        return [f"{self.alter(table_name)} DROP CONSTRAINT {self.quote(table_name + '_pkey')};"]

    def add_table(self, table: Table) -> list[str]:
        lines = super().add_table(table)
        if table.note:
            lines.extend(self.alter_table_note(table))
        for column in table.columns:
            if column.note:
                lines.append(self._column_note(table.name, column.name, column.note))
        return lines

    def add_column(self, change: AddColumn) -> list[str]:
        lines = super().add_column(change)
        column = change.column
        if column.note:
            lines.append(self._column_note(change.table_name, column.name, column.note))
        return lines

    def alter_column(self, change: AlterColumn) -> list[str]:
        old = change.old
        new = change.new
        actions: list[str] = []
        if old.type != new.type:
            actions.append(f"TYPE {type_name(new.type, self.dialect)}")
        if old.is_null != new.is_null:
            actions.append("DROP NOT NULL" if new.is_null else "SET NOT NULL")
        if old.default != new.default:
            if new.default:
                actions.append(f"SET DEFAULT {default_value(new, self.dialect)}")
            else:
                actions.append("DROP DEFAULT")
        start = f"{self.alter(change.table.name)} ALTER COLUMN {self.quote(new.name)}"
        lines = [f"{start} {action};" for action in actions]
        lines.extend(self.change_reference(change, "CONSTRAINT"))
        if change.is_note_changed():
            lines.append(self._column_note(change.table.name, new.name, new.note))
        return lines

    def alter_table_note(self, table: Table) -> list[str]:
        return [f"COMMENT ON TABLE {self.quote(table.name)} IS {table.note or 'NULL'};"]

    def _column_note(self, table_name: str, column_name: str, note: str) -> str:
        place = f"{self.quote(table_name)}.{self.quote(column_name)}"
        return f"COMMENT ON COLUMN {place} IS {note or 'NULL'};"
