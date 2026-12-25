"""Writes the SQL statements of a list of changes."""

from changes.kinds import (
    NOTHING,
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
    differs_in_definition,
)
from schema.model import Column, Index, Table
from schema.words import enum_words
from sql.dialects import MYSQL, POSTGRES, SQLITE, default_value, quote, quoted_words, type_name

NO_TEXT = "''"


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
            return self._add_table(change.table)
        if isinstance(change, RenameColumn):
            old = self._quote(change.old_name)
            new = self._quote(change.detail)
            return [f"{self._alter_table(change.table_name)} RENAME COLUMN {old} TO {new};"]
        if isinstance(change, AlterTable):
            return self._alter_table_note(change.table)
        if isinstance(change, DropKey):
            return self._drop_key(change.name)
        if isinstance(change, DropColumn):
            if change.was_key and self.dialect == SQLITE:
                return []  # the table is built anew without it
            column_name = self._quote(change.column_name)
            return [f"{self._alter_table(change.table_name)} DROP COLUMN {column_name};"]
        if isinstance(change, AddColumn):
            return self._add_column(change)
        if isinstance(change, AlterColumn):
            return self._alter_column(change)
        if isinstance(change, AddKey):
            return self._add_key(change)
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

    def _definition(self, column: Column, key_follows: bool = False) -> str:
        """The definition; with `key_follows` a later statement makes the key."""
        constraint = "" if column.is_null else "NOT NULL"
        if column.is_key and not key_follows:
            constraint = "PRIMARY KEY"
        start = self._column_start(column, constraint)
        if column.reference():
            start = f"{start} {self._references(column)}"
        if enum_words(column.type) and self.dialect != MYSQL:
            start = f"{start} {self._check(column)}"
        return start + self._note_part(column.note)

    def _check(self, column: Column) -> str:
        """The rule that a column has one of the words of its enum."""
        return f"CHECK ({self._quote(column.name)} IN ({quoted_words(column.type)}))"

    def _note_part(self, note: str) -> str:
        """The end of a definition or of CREATE TABLE that holds a note."""
        return f" COMMENT {note}" if note and self.dialect == MYSQL else ""

    def _comment_on_table(self, table: Table) -> str:
        return f"COMMENT ON TABLE {self._quote(table.name)} IS {table.note or 'NULL'};"

    def _comment_on_column(self, table_name: str, column: Column) -> str:
        place = f"{self._quote(table_name)}.{self._quote(column.name)}"
        return f"COMMENT ON COLUMN {place} IS {column.note or 'NULL'};"

    def _references(self, column: Column) -> str:
        table = self._quote(column.reference_table)
        return f"REFERENCES {table} ({self._quote(column.reference_column)})"

    def _create_table(self, table: Table, name: str) -> list[str]:
        """CREATE TABLE for the columns and the key, under the given name."""
        definitions = [self._definition(column) for column in table.columns]
        for key in table.key_lines:
            definitions.append(f"PRIMARY KEY ({self._quoted_list(key.columns)})")
        lines = [f"CREATE TABLE {self._quote(name)} ("]
        lines.extend([f"  {definition}," for definition in definitions[:-1]])
        lines.append(f"  {definitions[-1]}")
        lines.append(f"){self._note_part(table.note)};")
        return lines

    def _add_table(self, table: Table) -> list[str]:
        lines = self._create_table(table, table.name)
        if self.dialect == POSTGRES:
            if table.note:
                lines.append(self._comment_on_table(table))
            for column in table.columns:
                if column.note:
                    lines.append(self._comment_on_column(table.name, column))
        return lines

    def _alter_table_note(self, table: Table) -> list[str]:
        if self.dialect == POSTGRES:
            return [self._comment_on_table(table)]
        if self.dialect == MYSQL:
            return [f"{self._alter_table(table.name)} COMMENT {table.note or NO_TEXT};"]
        return [f"-- note of {table.name}: {table.note or NOTHING}"]

    def _add_column(self, change: AddColumn) -> list[str]:
        column = change.column
        lines: list[str] = []
        if change.needs_value():
            lines.append(f"-- {change.name} needs a value in every row")
        definition = self._definition(column, key_follows=True)
        lines.append(f"{self._alter_table(change.table_name)} ADD COLUMN {definition};")
        if column.note and self.dialect == POSTGRES:
            lines.append(self._comment_on_column(change.table_name, column))
        return lines

    def _alter_column(self, change: AlterColumn) -> list[str]:
        if self.dialect == POSTGRES:
            lines = self._alter_in_postgres(change) + self._change_reference(change)
            if change.old.note != change.new.note:
                lines.append(self._comment_on_column(change.table.name, change.new))
            return lines
        if self.dialect == MYSQL:
            return self._alter_in_mysql(change) + self._change_reference(change)
        return self._alter_in_sqlite(change)

    def _alter_in_sqlite(self, change: AlterColumn) -> list[str]:
        old = change.old
        new = change.new
        lines: list[str] = []
        if old.note != new.note:
            lines.append(f"-- note of {change.name}: {new.note or NOTHING}")
        if differs_in_definition(old, new) or old.reference() != new.reference():
            lines.extend(self._rebuild_once(change.table, change.kept_indexes))
        return lines

    def _alter_in_mysql(self, change: AlterColumn) -> list[str]:
        if not differs_in_definition(change.old, change.new) and change.old.note == change.new.note:
            return []
        constraint = "" if change.new.is_null else "NOT NULL"
        definition = self._column_start(change.new, constraint) + self._note_part(change.new.note)
        return [f"{self._alter_table(change.table.name)} MODIFY COLUMN {definition};"]

    def _change_reference(self, change: AlterColumn) -> list[str]:
        """Takes away the old foreign key and adds the new one, if they differ."""
        old = change.old
        new = change.new
        if old.reference() == new.reference():
            return []
        start = self._alter_table(change.table.name)
        name = self._quote(f"{change.table.name}_{new.name}_fkey")
        lines: list[str] = []
        if old.reference():
            kind = "FOREIGN KEY" if self.dialect == MYSQL else "CONSTRAINT"
            lines.append(f"{start} DROP {kind} {name};")
        if new.reference():
            foreign_key = f"FOREIGN KEY ({self._quote(new.name)}) {self._references(new)}"
            lines.append(f"{start} ADD CONSTRAINT {name} {foreign_key};")
        return lines

    def _drop_key(self, table_name: str) -> list[str]:
        if self.dialect == SQLITE:
            return []  # the table is built anew with the new key
        if self.dialect == MYSQL:
            return [f"{self._alter_table(table_name)} DROP PRIMARY KEY;"]
        constraint = self._quote(f"{table_name}_pkey")
        return [f"{self._alter_table(table_name)} DROP CONSTRAINT {constraint};"]

    def _add_key(self, change: AddKey) -> list[str]:
        if self.dialect == SQLITE:
            return self._rebuild_once(change.table, change.kept_indexes)
        columns = self._quoted_list(change.table.key())
        return [f"{self._alter_table(change.table.name)} ADD PRIMARY KEY ({columns});"]

    def _alter_in_postgres(self, change: AlterColumn) -> list[str]:
        old = change.old
        new = change.new
        actions: list[str] = []
        if old.is_null != new.is_null:
            actions.append("DROP NOT NULL" if new.is_null else "SET NOT NULL")
        if old.default != new.default:
            if new.default:
                actions.append(f"SET DEFAULT {default_value(new, self.dialect)}")
            else:
                actions.append("DROP DEFAULT")
        start = f"{self._alter_table(change.table.name)} ALTER COLUMN {self._quote(new.name)}"
        return self._alter_type_in_postgres(change) + [f"{start} {action};" for action in actions]

    def _alter_type_in_postgres(self, change: AlterColumn) -> list[str]:
        """The new type, and the check that stands for an enum."""
        old_type = change.old.type
        new_type = change.new.type
        if old_type == new_type:
            return []
        start = self._alter_table(change.table.name)
        check_name = self._quote(f"{change.table.name}_{change.new.name}_check")
        has_enum = bool(enum_words(old_type) or enum_words(new_type))
        old_sql = type_name(old_type, self.dialect)
        new_sql = type_name(new_type, self.dialect)
        lines: list[str] = []
        if enum_words(old_type):
            lines.append(f"{start} DROP CONSTRAINT {check_name};")
        if not has_enum or old_sql != new_sql:
            lines.append(f"{start} ALTER COLUMN {self._quote(change.new.name)} TYPE {new_sql};")
        if enum_words(new_type):
            lines.append(f"{start} ADD CONSTRAINT {check_name} {self._check(change.new)};")
        return lines

    def _rebuild_once(self, table: Table, kept_indexes: list[Index]) -> list[str]:
        if table.name in self.rebuilt_tables:
            return []
        self.rebuilt_tables.add(table.name)
        return self._rebuild(table, kept_indexes)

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
