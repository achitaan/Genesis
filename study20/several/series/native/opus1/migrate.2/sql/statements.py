"""Writes the SQL statements of a list of changes."""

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
)
from schema.model import Column, Index, Table
from sql.dialects import MYSQL, POSTGRES, default_value, quote, type_name


class SqlWriter:
    def __init__(self, dialect: str) -> None:
        self.dialect = dialect
        self.rebuilt_tables: set[str] = set()  # built anew for sqlite

    def write(self, changes: list[Change]) -> list[str]:
        """The lines of the SQL for all the changes."""
        lines: list[str] = []
        for change in changes:
            lines.extend(self._change(change))
        return lines

    def _change(self, change: Change) -> list[str]:
        if isinstance(change, DropIndex):
            return [self._drop_index(change.index)]
        if isinstance(change, RenameTable):
            return [self._rename_table(change.name, change.detail)]
        if isinstance(change, AddTable):
            return self._create_table(change.table, change.table.name)
        if isinstance(change, RenameColumn):
            old = self._quote(change.old_name)
            new = self._quote(change.detail)
            return [f"{self._alter_table(change.table_name)} RENAME COLUMN {old} TO {new};"]
        if isinstance(change, DropColumn):
            column_name = self._quote(change.column_name)
            return [f"{self._alter_table(change.table_name)} DROP COLUMN {column_name};"]
        if isinstance(change, AddColumn):
            return self._add_column(change)
        if isinstance(change, AlterColumn):
            return self._alter_column(change)
        if isinstance(change, AddIndex):
            return [self._create_index(change.index)]
        if isinstance(change, DropTable):
            return [self._drop_table(change.name)]
        raise ValueError(f"unknown change {change.action} {change.what}")

    def _quote(self, name: str) -> str:
        return quote(name, self.dialect)

    def _quoted_list(self, names: list[str]) -> str:
        return ", ".join([self._quote(name) for name in names])

    def _alter_table(self, table_name: str) -> str:
        return f"ALTER TABLE {self._quote(table_name)}"

    def _rename_table(self, old_name: str, new_name: str) -> str:
        return f"{self._alter_table(old_name)} RENAME TO {self._quote(new_name)};"

    def _drop_table(self, table_name: str) -> str:
        return f"DROP TABLE {self._quote(table_name)};"

    def _drop_index(self, index: Index) -> str:
        place = f" ON {self._quote(index.table)}" if self.dialect == MYSQL else ""
        return f"DROP INDEX {self._quote(index.name())}{place};"

    def _create_index(self, index: Index) -> str:
        kind = "UNIQUE INDEX" if index.is_unique else "INDEX"
        name = self._quote(index.name())
        columns = self._quoted_list(index.columns)
        return f"CREATE {kind} {name} ON {self._quote(index.table)} ({columns});"

    def _column_start(self, column: Column, constraint: str) -> str:
        """Name, type, constraint and default value of a definition."""
        parts = [self._quote(column.name), type_name(column.type, self.dialect)]
        if constraint:
            parts.append(constraint)
        if column.default:
            parts.append(f"DEFAULT {default_value(column, self.dialect)}")
        return " ".join(parts)

    def _definition(self, column: Column) -> str:
        constraint = "" if column.is_null else "NOT NULL"
        if column.is_key:
            constraint = "PRIMARY KEY"
        start = self._column_start(column, constraint)
        if not column.reference_table:
            return start
        table = self._quote(column.reference_table)
        return f"{start} REFERENCES {table} ({self._quote(column.reference_column)})"

    def _create_table(self, table: Table, name: str) -> list[str]:
        """CREATE TABLE for the columns and key of the table, under the given name."""
        parts = [self._definition(column) for column in table.columns]
        if table.has_key_line():
            parts.append(f"PRIMARY KEY ({self._quoted_list(table.key_columns())})")
        lines = [f"CREATE TABLE {self._quote(name)} ("]
        last = len(parts) - 1
        for index, part in enumerate(parts):
            comma = "," if index < last else ""
            lines.append(f"  {part}{comma}")
        lines.append(");")
        return lines

    def _add_column(self, change: AddColumn) -> list[str]:
        column = change.column
        lines: list[str] = []
        if not column.is_null and not column.default:
            lines.append(f"-- {change.name} needs a value in every row")
        definition = self._definition(column)
        lines.append(f"{self._alter_table(change.table_name)} ADD COLUMN {definition};")
        return lines

    def _alter_column(self, change: AlterColumn) -> list[str]:
        if self.dialect == POSTGRES:
            return self._alter_in_postgres(change)
        if self.dialect == MYSQL:
            constraint = "" if change.new.is_null else "NOT NULL"
            definition = self._column_start(change.new, constraint)
            return [f"{self._alter_table(change.table.name)} MODIFY COLUMN {definition};"]
        if change.table.name in self.rebuilt_tables:
            return []
        self.rebuilt_tables.add(change.table.name)
        return self._rebuild(change.table, change.kept_indexes)

    def _alter_in_postgres(self, change: AlterColumn) -> list[str]:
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
        start = f"{self._alter_table(change.table.name)} ALTER COLUMN {self._quote(new.name)}"
        return [f"{start} {action};" for action in actions]

    def _rebuild(self, table: Table, kept_indexes: list[Index]) -> list[str]:
        """Builds a table anew, as sqlite cannot alter columns."""
        new_name = f"new_{table.name}"
        columns = self._quoted_list([column.name for column in table.columns])
        old_table = self._quote(table.name)
        lines = self._create_table(table, new_name)
        lines.append(
            f"INSERT INTO {self._quote(new_name)} ({columns}) SELECT {columns} FROM {old_table};"
        )
        lines.append(self._drop_table(table.name))
        lines.append(self._rename_table(new_name, table.name))
        for index in kept_indexes:
            lines.append(self._create_index(index))
        return lines


def changes_as_sql(changes: list[Change], dialect: str) -> list[str]:
    return SqlWriter(dialect).write(changes)
