"""SQL for MySQL."""

from changes.kinds import AlterColumn
from schema.model import Column, Index, Table
from sql.dialects import MYSQL
from sql.writer import SqlWriter


def _with_note(text: str, note: str) -> str:
    return f"{text} COMMENT {note}" if note else text


class MysqlWriter(SqlWriter):
    def __init__(self) -> None:
        super().__init__(MYSQL)

    def drop_index(self, index: Index) -> str:
        return f"DROP INDEX {self.quote(index.name())} ON {self.quote(index.table)};"

    def drop_key(self, table_name: str) -> list[str]:
        return [f"{self.alter(table_name)} DROP PRIMARY KEY;"]

    def value_check(self, column: Column) -> str:
        return ""  # the type itself has the words

    def definition(self, column: Column, constraint: str) -> str:
        return _with_note(super().definition(column, constraint), column.note)

    def create_table(self, table: Table, name: str) -> list[str]:
        lines = super().create_table(table, name)
        lines[-1] = f"{_with_note(')', table.note)};"
        return lines

    def alter_column(self, change: AlterColumn) -> list[str]:
        new = change.new
        lines: list[str] = []
        if change.is_definition_changed() or change.is_note_changed():
            definition = _with_note(self.column_start(new, self.null_constraint(new)), new.note)
            lines.append(f"{self.alter(change.table.name)} MODIFY COLUMN {definition};")
        lines.extend(self.change_reference(change, "FOREIGN KEY"))
        return lines

    def alter_table_note(self, table: Table) -> list[str]:
        note = table.note or "''"
        return [f"{self.alter(table.name)} COMMENT {note};"]
