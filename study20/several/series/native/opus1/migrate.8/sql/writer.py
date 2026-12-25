"""The SQL that all databases share; the subclasses add what each does its own way."""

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
)
from schema.model import Column, Index, Table
from schema.words import enum_words
from sql.dialects import default_value, quote, text_list, type_name


class SqlWriter:
    def __init__(self, dialect: str) -> None:
        self.dialect = dialect

    def write(self, changes: list[Change]) -> list[str]:
        """The lines of the SQL for all the changes."""
        lines: list[str] = []
        for change in changes:
            lines.extend(self._change(change))
        return lines

    def _change(self, change: Change) -> list[str]:
        if isinstance(change, DropIndex):
            return [self.drop_index(change.index)]
        if isinstance(change, RenameTable):
            return [self.rename_table(change.name, change.detail)]
        if isinstance(change, AddTable):
            return self.add_table(change.table)
        if isinstance(change, RenameColumn):
            old = self.quote(change.old_name)
            new = self.quote(change.detail)
            return [f"{self.alter(change.table_name)} RENAME COLUMN {old} TO {new};"]
        if isinstance(change, DropKey):
            return self.drop_key(change.name)
        if isinstance(change, DropColumn):
            return self.drop_column(change)
        if isinstance(change, AddColumn):
            return self.add_column(change)
        if isinstance(change, AlterColumn):
            return self.alter_column(change)
        if isinstance(change, AddKey):
            return self.add_key(change)
        if isinstance(change, AlterTable):
            return self.alter_table_note(change.table)
        if isinstance(change, AddIndex):
            return [self.create_index(change.index)]
        if isinstance(change, DropTable):
            return [self.drop_table(change.name)]
        raise ValueError(f"unknown change {change.action} {change.what}")

    # What each database does its own way.

    def drop_key(self, table_name: str) -> list[str]:
        raise NotImplementedError

    def alter_column(self, change: AlterColumn) -> list[str]:
        raise NotImplementedError

    def alter_table_note(self, table: Table) -> list[str]:
        """Gives a table its new note, or takes the old one away."""
        raise NotImplementedError

    # What they have in common, with the exceptions in the subclasses.

    def quote(self, name: str) -> str:
        return quote(name, self.dialect)

    def quoted_list(self, names: list[str]) -> str:
        return ", ".join([self.quote(name) for name in names])

    def alter(self, table_name: str) -> str:
        return f"ALTER TABLE {self.quote(table_name)}"

    def rename_table(self, old_name: str, new_name: str) -> str:
        return f"{self.alter(old_name)} RENAME TO {self.quote(new_name)};"

    def drop_table(self, table_name: str) -> str:
        return f"DROP TABLE {self.quote(table_name)};"

    def drop_index(self, index: Index) -> str:
        return f"DROP INDEX {self.quote(index.name())};"

    def create_index(self, index: Index) -> str:
        kind = "UNIQUE INDEX" if index.is_unique else "INDEX"
        name = self.quote(index.name())
        columns = self.quoted_list(index.columns)
        return f"CREATE {kind} {name} ON {self.quote(index.table)} ({columns});"

    def null_constraint(self, column: Column) -> str:
        return "" if column.is_null else "NOT NULL"

    def column_start(self, column: Column, constraint: str) -> str:
        """Name, type, constraint and default value of a definition."""
        parts = [self.quote(column.name), type_name(column.type, self.dialect)]
        if constraint:
            parts.append(constraint)
        if column.default:
            parts.append(f"DEFAULT {default_value(column, self.dialect)}")
        return " ".join(parts)

    def references(self, column: Column) -> str:
        table = self.quote(column.reference_table)
        return f"REFERENCES {table} ({self.quote(column.reference_column)})"

    def value_check(self, column: Column) -> str:
        """The condition that keeps a column to the words of its enum, or an empty text."""
        words = enum_words(column.type)
        if not words:
            return ""
        return f"CHECK ({self.quote(column.name)} IN ({text_list(words)}))"

    def definition(self, column: Column, constraint: str) -> str:
        parts = [self.column_start(column, constraint)]
        if column.reference_table:
            parts.append(self.references(column))
        check = self.value_check(column)
        if check:
            parts.append(check)
        return " ".join(parts)

    def create_table(self, table: Table, name: str) -> list[str]:
        """CREATE TABLE for the columns and key of the table, under the given name."""
        parts: list[str] = []
        for column in table.columns:
            constraint = "PRIMARY KEY" if column.is_key else self.null_constraint(column)
            parts.append(self.definition(column, constraint))
        if table.has_key_line():
            parts.append(f"PRIMARY KEY ({self.quoted_list(table.key_columns())})")
        lines = [f"CREATE TABLE {self.quote(name)} ("]
        last = len(parts) - 1
        for index, part in enumerate(parts):
            comma = "," if index < last else ""
            lines.append(f"  {part}{comma}")
        lines.append(");")
        return lines

    def add_table(self, table: Table) -> list[str]:
        return self.create_table(table, table.name)

    def add_key(self, change: AddKey) -> list[str]:
        columns = self.quoted_list(change.table.key_columns())
        return [f"{self.alter(change.table.name)} ADD PRIMARY KEY ({columns});"]

    def drop_column(self, change: DropColumn) -> list[str]:
        return [f"{self.alter(change.table_name)} DROP COLUMN {self.quote(change.column_name)};"]

    def add_column(self, change: AddColumn) -> list[str]:
        column = change.column
        lines: list[str] = []
        if change.needs_value():
            lines.append(f"-- {change.name} needs a value in every row")
        definition = self.definition(column, self.null_constraint(column))
        lines.append(f"{self.alter(change.table_name)} ADD COLUMN {definition};")
        return lines

    def change_reference(self, change: AlterColumn, drop: str) -> list[str]:
        """The statements for a column that refers to something else.

        `drop` is what the database calls the constraint when it is dropped.
        """
        if not change.is_reference_changed():
            return []
        column = change.new
        start = self.alter(change.table.name)
        name = self.quote(f"{change.table.name}_{column.name}_fkey")
        lines: list[str] = []
        if change.old_reference:
            lines.append(f"{start} DROP {drop} {name};")
        if column.reference_table:
            key = f"FOREIGN KEY ({self.quote(column.name)}) {self.references(column)}"
            lines.append(f"{start} ADD CONSTRAINT {name} {key};")
        return lines
