"""Writes the SQL for changes."""

from changes.change import Change
from schema.model import Column, Index, Table
from sql.dialects import quote, quote_list, sql_type, sql_value


def changes_as_sql(changes: list[Change], dialect: str) -> list[str]:
    """The lines of SQL for all changes."""
    writer = SqlWriter(dialect)
    for change in changes:
        writer.write(change)
    return writer.lines


class SqlWriter:
    def __init__(self, dialect: str) -> None:
        self.dialect = dialect
        self.lines: list[str] = []
        self.rebuilt: set[str] = set()  # tables built anew, only in sqlite

    def write(self, change: Change) -> None:
        if change.what == "table":
            self._write_table_change(change)
        elif change.what == "index":
            self._write_index_change(change)
        else:
            self._write_column_change(change)

    def _quote(self, name: str) -> str:
        return quote(name, self.dialect)

    def _write_table_change(self, change: Change) -> None:
        if change.action == "add":
            self._create_table(change.table, change.table.name)
        elif change.action == "drop":
            self.lines.append(f"DROP TABLE {self._quote(change.name)};")
        else:
            self._rename_table(change.name, change.detail)

    def _create_table(self, table: Table, name: str) -> None:
        self.lines.append(f"CREATE TABLE {self._quote(name)} (")
        definitions = [self._definition(column) for column in table.columns]
        for key_line in table.key_lines:
            definitions.append("PRIMARY KEY " + quote_list(key_line.columns, self.dialect))
        last = len(definitions) - 1
        for number, definition in enumerate(definitions):
            comma = "," if number < last else ""
            self.lines.append("  " + definition + comma)
        self.lines.append(");")

    def _rename_table(self, old: str, new: str) -> None:
        self.lines.append(f"ALTER TABLE {self._quote(old)} RENAME TO {self._quote(new)};")

    def _write_index_change(self, change: Change) -> None:
        index = change.index
        if index is None:
            return
        if change.action == "add":
            self._create_index(index)
            return
        line = "DROP INDEX " + self._quote(index.name())
        if self.dialect == "mysql":
            line += " ON " + self._quote(index.table)
        self.lines.append(line + ";")

    def _create_index(self, index: Index) -> None:
        start = "CREATE UNIQUE INDEX " if index.unique else "CREATE INDEX "
        columns = quote_list(index.columns, self.dialect)
        self.lines.append(f"{start}{self._quote(index.name())} ON {self._quote(index.table)} {columns};")

    def _write_column_change(self, change: Change) -> None:
        start = f"ALTER TABLE {self._quote(change.table.name)} "
        if change.action == "rename":
            old_name = change.name.split(".")[1]
            self.lines.append(
                f"{start}RENAME COLUMN {self._quote(old_name)} TO {self._quote(change.detail)};"
            )
            return
        column = change.column
        if column is None:
            return
        if change.action == "drop":
            self.lines.append(f"{start}DROP COLUMN {self._quote(column.name)};")
        elif change.action == "add":
            if not column.null and column.default == "":
                self.lines.append(f"-- {change.name} needs a value in every row")
            self.lines.append(f"{start}ADD COLUMN {self._definition(column)};")
        elif self.dialect == "sqlite":
            self._rebuild_table(change)
        elif self.dialect == "mysql":
            self.lines.append(f"{start}MODIFY COLUMN {self._plain_definition(column, False)};")
        elif change.before is not None:
            self._alter_in_postgres(start, change.before, column)

    def _alter_in_postgres(self, start: str, before: Column, after: Column) -> None:
        start += f"ALTER COLUMN {self._quote(after.name)} "
        if before.type != after.type:
            self.lines.append(f"{start}TYPE {sql_type(after.type, self.dialect)};")
        if before.null != after.null:
            self.lines.append(start + ("DROP NOT NULL;" if after.null else "SET NOT NULL;"))
        if before.default != after.default:
            if after.default == "":
                self.lines.append(start + "DROP DEFAULT;")
            else:
                self.lines.append(f"{start}SET DEFAULT {sql_value(after.default, self.dialect)};")

    def _rebuild_table(self, change: Change) -> None:
        """sqlite cannot alter columns: the table is copied to a new one."""
        table = change.table
        if table.name in self.rebuilt:
            return
        self.rebuilt.add(table.name)
        new_name = "new_" + table.name
        self._create_table(table, new_name)
        names = [column.name for column in table.columns]
        columns = quote_list(names, self.dialect)
        self.lines.append(
            f"INSERT INTO {self._quote(new_name)} {columns}"
            f" SELECT {columns[1:-1]} FROM {self._quote(table.name)};"
        )
        self.lines.append(f"DROP TABLE {self._quote(table.name)};")
        self._rename_table(new_name, table.name)
        for index in change.kept_indexes:
            self._create_index(index)

    def _definition(self, column: Column) -> str:
        text = self._plain_definition(column, column.key)
        reference = column.reference
        if reference is not None:
            text += f" REFERENCES {self._quote(reference.table)} ({self._quote(reference.column)})"
        return text

    def _plain_definition(self, column: Column, as_key: bool) -> str:
        """The definition of a column without what it refers to."""
        text = self._quote(column.name) + " " + sql_type(column.type, self.dialect)
        if as_key:
            text += " PRIMARY KEY"
        elif not column.null:
            text += " NOT NULL"
        if column.default != "":
            text += " DEFAULT " + sql_value(column.default, self.dialect)
        return text
