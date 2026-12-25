"""Writes the SQL for changes."""

from changes.change import Change
from changes.differences import same_definition
from schema.model import Column, Index, Table
from schema.words import enum_words
from sql.comments import changed_table_note, comment_on_column, comment_on_table
from sql.definitions import (column_comment, create_table, definition,
                             plain_definition, references)
from sql.dialects import check_condition, quote, quote_list, sql_type, sql_value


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
        elif change.what == "key":
            self._write_key_change(change)
        else:
            self._write_column_change(change)

    def _quote(self, name: str) -> str:
        return quote(name, self.dialect)

    def _write_table_change(self, change: Change) -> None:
        if change.action == "add":
            self._add_table(change.table)
        elif change.action == "drop":
            self.lines.append(f"DROP TABLE {self._quote(change.name)};")
        elif change.action == "rename":
            self._rename_table(change.name, change.detail)
        else:
            self.lines.append(changed_table_note(change.name, change.table.note, self.dialect))

    def _add_table(self, table: Table) -> None:
        self.lines.extend(create_table(table, table.name, self.dialect))
        if self.dialect != "postgres":
            return
        if table.note != "":
            self.lines.append(comment_on_table(table.name, table.note, self.dialect))
        for column in table.columns:
            if column.note != "":
                self._comment_on_column(table.name, column)

    def _comment_on_column(self, table: str, column: Column) -> None:
        self.lines.append(comment_on_column(table, column.name, column.note, self.dialect))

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

    def _write_key_change(self, change: Change) -> None:
        start = f"ALTER TABLE {self._quote(change.table.name)} "
        if self.dialect == "sqlite":
            # A dropped key needs nothing: the table is built anew.
            if change.action == "add":
                self._rebuild_table(change)
        elif change.action == "add":
            columns = quote_list(change.key_columns, self.dialect)
            self.lines.append(f"{start}ADD PRIMARY KEY {columns};")
        elif self.dialect == "mysql":
            self.lines.append(start + "DROP PRIMARY KEY;")
        else:
            self.lines.append(f"{start}DROP CONSTRAINT {self._quote(change.table.name + '_pkey')};")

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
            # sqlite loses a column of the old key when it builds the table anew.
            if self.dialect != "sqlite" or not change.in_old_key:
                self.lines.append(f"{start}DROP COLUMN {self._quote(column.name)};")
        elif change.action == "add":
            if not column.null and column.default == "":
                self.lines.append(f"-- {change.name} needs a value in every row")
            # A key column becomes the key by the change that adds the key.
            self.lines.append(f"{start}ADD COLUMN {definition(column, False, self.dialect)};")
            if self.dialect == "postgres" and column.note != "":
                self._comment_on_column(change.table.name, column)
        elif self.dialect == "sqlite":
            self._alter_in_sqlite(change, column)
        elif change.before is not None:
            self._alter_column(start, change, change.before, column)

    def _alter_in_sqlite(self, change: Change, column: Column) -> None:
        """A note is only mentioned; all else needs the table built anew."""
        if change.new_note:
            self.lines.append(f"-- note of {change.name}: {column.note or 'none'}")
        before = change.before
        if before is not None and (change.new_reference or not same_definition(before, column)):
            self._rebuild_table(change)

    def _alter_column(self, start: str, change: Change, before: Column, after: Column) -> None:
        """In postgres and mysql: type, null and default, then the reference."""
        if self.dialect == "postgres":
            self._alter_in_postgres(change.table.name, before, after)
        elif change.new_note or not same_definition(before, after):
            text = plain_definition(after, False, self.dialect) + column_comment(after, self.dialect)
            self.lines.append(f"{start}MODIFY COLUMN {text};")
        if change.new_reference:
            self._change_reference(change.table.name, before, after)
        if change.new_note and self.dialect == "postgres":
            self._comment_on_column(change.table.name, after)

    def _change_reference(self, table: str, before: Column, after: Column) -> None:
        start = f"ALTER TABLE {self._quote(table)} "
        constraint = self._quote(table + "_" + after.name + "_fkey")
        if before.reference is not None:
            kind = "FOREIGN KEY" if self.dialect == "mysql" else "CONSTRAINT"
            self.lines.append(f"{start}DROP {kind} {constraint};")
        if after.reference is not None:
            self.lines.append(f"{start}ADD CONSTRAINT {constraint} FOREIGN KEY "
                              f"({self._quote(after.name)}){references(after, self.dialect)};")

    def _alter_in_postgres(self, table: str, before: Column, after: Column) -> None:
        start = f"ALTER TABLE {self._quote(table)} ALTER COLUMN {self._quote(after.name)} "
        if before.type != after.type:
            self._alter_type_in_postgres(table, before, after)
        if before.null != after.null:
            self.lines.append(start + ("DROP NOT NULL;" if after.null else "SET NOT NULL;"))
        if before.default != after.default:
            if after.default == "":
                self.lines.append(start + "DROP DEFAULT;")
            else:
                self.lines.append(f"{start}SET DEFAULT {sql_value(after.default, self.dialect)};")

    def _alter_type_in_postgres(self, table: str, before: Column, after: Column) -> None:
        """An enum is TEXT with a constraint `t_c_check`."""
        table_start = f"ALTER TABLE {self._quote(table)} "
        column_start = f"{table_start}ALTER COLUMN {self._quote(after.name)} "
        constraint = self._quote(f"{table}_{after.name}_check")
        old_type = sql_type(before.type, self.dialect)
        new_type = sql_type(after.type, self.dialect)
        from_enum = len(enum_words(before.type)) > 0
        to_enum = len(enum_words(after.type)) > 0
        if from_enum:
            self.lines.append(f"{table_start}DROP CONSTRAINT {constraint};")
        if not (from_enum or to_enum) or old_type != "TEXT" or new_type != "TEXT":
            self.lines.append(f"{column_start}TYPE {new_type};")
        if to_enum:
            condition = check_condition(after.name, after.type, self.dialect)
            self.lines.append(f"{table_start}ADD CONSTRAINT {constraint} {condition};")

    def _rebuild_table(self, change: Change) -> None:
        """sqlite cannot alter columns: the table is copied to a new one."""
        table = change.table
        if table.name in self.rebuilt:
            return
        self.rebuilt.add(table.name)
        new_name = "new_" + table.name
        self.lines.extend(create_table(table, new_name, self.dialect))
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
