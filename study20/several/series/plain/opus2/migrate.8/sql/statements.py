"""The SQL of a list of changes."""
from changes.change import Change
from schema.model import Column, Index, Table, enum_values
from sql.dialects import Dialect


class Writer:
    """`kept_indexes` are the identities of the indexes of the old schema."""

    def __init__(self, dialect: Dialect, kept_indexes: set[str]):
        self.dialect = dialect
        self.kept_indexes = kept_indexes
        self.rebuilt: set[str] = set()
        self.lines: list[str] = []

    def definition(self, column: Column, with_key: bool, with_reference: bool) -> str:
        text = self.dialect.quote(column.name) + " " + self.dialect.type_name(column.kind)
        if column.key and with_key:
            text += " PRIMARY KEY"
        elif not column.null:
            text += " NOT NULL"
        if column.default != "":
            text += " DEFAULT " + self.dialect.value(column.default)
        if column.ref_table != "" and with_reference:
            text += " " + self.references(column)
        if column.note != "" and self.dialect.name == "mysql":
            text += " COMMENT " + column.note
        if enum_values(column.kind) and self.dialect.name != "mysql":
            text += " " + self.dialect.value_check(column.name, column.kind)
        return text

    def comment_on_table(self, table: Table) -> None:
        """Only for postgres, like comment_on_column."""
        self.lines.append("COMMENT ON TABLE " + self.dialect.quote(table.name) + " IS "
                          + (table.note or "NULL") + ";")

    def comment_on_column(self, table: Table, column: Column) -> None:
        self.lines.append("COMMENT ON COLUMN " + self.dialect.quote(table.name) + "."
                          + self.dialect.quote(column.name) + " IS "
                          + (column.note or "NULL") + ";")

    def references(self, column: Column) -> str:
        return ("REFERENCES " + self.dialect.quote(column.ref_table) + " ("
                + self.dialect.quote(column.ref_column) + ")")

    def primary_key(self, table: Table) -> str:
        return "PRIMARY KEY (" + self.dialect.quote_list(table.key_columns()) + ")"

    def alter_start(self, table: str) -> str:
        return "ALTER TABLE " + self.dialect.quote(table) + " "

    def create_table(self, table: Table, name: str) -> None:
        self.lines.append("CREATE TABLE " + self.dialect.quote(name) + " (")
        parts = [self.definition(column, True, True) for column in table.columns]
        if len(table.key_lines) > 0:
            parts.append(self.primary_key(table))
        for position in range(len(parts)):
            comma = "," if position + 1 < len(parts) else ""
            self.lines.append("  " + parts[position] + comma)
        if table.note != "" and self.dialect.name == "mysql":
            self.lines.append(") COMMENT " + table.note + ";")
        else:
            self.lines.append(");")

    def add_table(self, table: Table) -> None:
        self.create_table(table, table.name)
        if self.dialect.name == "postgres":
            if table.note != "":
                self.comment_on_table(table)
            for column in table.columns:
                if column.note != "":
                    self.comment_on_column(table, column)

    def create_index(self, table: str, index: Index) -> None:
        kind = "UNIQUE INDEX " if index.unique else "INDEX "
        self.lines.append("CREATE " + kind + self.dialect.quote(index.name(table)) + " ON "
                          + self.dialect.quote(table) + " ("
                          + self.dialect.quote_list(index.columns) + ");")

    def rebuild(self, table: Table) -> None:
        """What sqlite does in place of altering columns and the key, once per table."""
        if table.name in self.rebuilt:
            return
        self.rebuilt.add(table.name)
        temporary = "new_" + table.name
        columns = self.dialect.quote_list([column.name for column in table.columns])
        self.create_table(table, temporary)
        self.lines.append("INSERT INTO " + self.dialect.quote(temporary) + " (" + columns
                          + ") SELECT " + columns + " FROM "
                          + self.dialect.quote(table.name) + ";")
        self.lines.append("DROP TABLE " + self.dialect.quote(table.name) + ";")
        self.lines.append(self.alter_start(temporary) + "RENAME TO "
                          + self.dialect.quote(table.name) + ";")
        for index in table.indexes:
            if index.identity(table.name) in self.kept_indexes:
                self.create_index(table.name, index)

    def alter_column(self, change: Change) -> None:
        old = change.previous
        new = change.column
        new_note = old.note != new.note
        new_definition = (old.kind != new.kind or old.null != new.null
                          or old.default != new.default)
        if self.dialect.name == "sqlite":
            if new_note:
                self.note_line(change.table.name + "." + new.name, new.note)
            if new_definition or change.new_reference:
                self.rebuild(change.table)
            return
        if self.dialect.name == "postgres":
            self.alter_parts(change)
        elif new_definition or new_note:
            self.lines.append(self.alter_start(change.table.name) + "MODIFY COLUMN "
                              + self.definition(new, False, False) + ";")
        if change.new_reference:
            self.alter_reference(change)
        if new_note and self.dialect.name == "postgres":
            self.comment_on_column(change.table, new)

    def note_line(self, name: str, note: str) -> None:
        """What sqlite, which cannot keep notes, gets in their place."""
        self.lines.append("-- note of " + name + ": " + (note or "none"))

    def alter_table_note(self, table: Table) -> None:
        if self.dialect.name == "postgres":
            self.comment_on_table(table)
        elif self.dialect.name == "mysql":
            self.lines.append(self.alter_start(table.name) + "COMMENT "
                              + (table.note or "''") + ";")
        else:
            self.note_line(table.name, table.note)

    def alter_reference(self, change: Change) -> None:
        table = change.table.name
        column = change.column
        name = self.dialect.quote(table + "_" + column.name + "_fkey")
        if change.previous.ref_table != "":
            kind = "FOREIGN KEY " if self.dialect.name == "mysql" else "CONSTRAINT "
            self.lines.append(self.alter_start(table) + "DROP " + kind + name + ";")
        if column.ref_table != "":
            self.lines.append(self.alter_start(table) + "ADD CONSTRAINT " + name
                              + " FOREIGN KEY (" + self.dialect.quote(column.name) + ") "
                              + self.references(column) + ";")

    def alter_parts(self, change: Change) -> None:
        """A statement for each of type, null and default that differs."""
        table = change.table.name
        old = change.previous
        new = change.column
        start = self.alter_start(table) + "ALTER COLUMN " + self.dialect.quote(new.name) + " "
        if old.kind != new.kind:
            self.alter_type(change, start)
        if old.null != new.null:
            self.lines.append(start + ("DROP" if new.null else "SET") + " NOT NULL;")
        if old.default != new.default:
            if new.default == "":
                self.lines.append(start + "DROP DEFAULT;")
            else:
                self.lines.append(start + "SET DEFAULT "
                                  + self.dialect.value(new.default) + ";")

    def alter_type(self, change: Change, start: str) -> None:
        """For postgres, where the words of an enum are a constraint of their own."""
        table = self.alter_start(change.table.name)
        column = change.column
        constraint = self.dialect.quote(change.table.name + "_" + column.name + "_check")
        old_kind = change.previous.kind
        was_enum = len(enum_values(old_kind)) > 0
        is_enum = len(enum_values(column.kind)) > 0
        old_type = self.dialect.type_name(old_kind)
        new_type = self.dialect.type_name(column.kind)
        if was_enum:
            self.lines.append(table + "DROP CONSTRAINT " + constraint + ";")
        if old_type != new_type:
            self.lines.append(start + "TYPE " + new_type + ";")
        if is_enum:
            self.lines.append(table + "ADD CONSTRAINT " + constraint + " "
                              + self.dialect.value_check(column.name, column.kind) + ";")

    def index_statement(self, change: Change) -> None:
        index = change.table.indexes[change.index_position]
        if change.action == "add":
            self.create_index(change.table.name, index)
            return
        text = "DROP INDEX " + self.dialect.quote(change.name)
        if self.dialect.name == "mysql":
            text += " ON " + self.dialect.quote(change.table.name)
        self.lines.append(text + ";")

    def table_statement(self, change: Change) -> None:
        if change.action == "add":
            self.add_table(change.table)
        elif change.action == "alter":
            self.alter_table_note(change.table)
        elif change.action == "drop":
            self.lines.append("DROP TABLE " + self.dialect.quote(change.table.name) + ";")
        else:
            self.lines.append(self.alter_start(change.old_name) + "RENAME TO "
                              + self.dialect.quote(change.detail) + ";")

    def key_statement(self, change: Change) -> None:
        table = change.table
        start = self.alter_start(table.name)
        if self.dialect.name == "sqlite":
            if change.action == "add":
                self.rebuild(table)
        elif change.action == "add":
            self.lines.append(start + "ADD " + self.primary_key(table) + ";")
        elif self.dialect.name == "mysql":
            self.lines.append(start + "DROP PRIMARY KEY;")
        else:
            self.lines.append(start + "DROP CONSTRAINT "
                              + self.dialect.quote(table.name + "_pkey") + ";")

    def column_statement(self, change: Change) -> None:
        table = change.table.name
        column = change.column
        if change.action == "rename":
            self.lines.append(self.alter_start(table) + "RENAME COLUMN "
                              + self.dialect.quote(change.old_name) + " TO "
                              + self.dialect.quote(column.name) + ";")
        elif change.action == "drop":
            if change.was_in_key and self.dialect.name == "sqlite":
                return  # the table is built anew without the column
            self.lines.append(self.alter_start(table) + "DROP COLUMN "
                              + self.dialect.quote(column.name) + ";")
        elif change.action == "add":
            if column.needs_value():
                self.lines.append("-- " + table + "." + column.name
                                  + " needs a value in every row")
            self.lines.append(self.alter_start(table) + "ADD COLUMN "
                              + self.definition(column, False, True) + ";")
            if column.note != "" and self.dialect.name == "postgres":
                self.comment_on_column(change.table, column)
        else:
            self.alter_column(change)

    def write(self, change: Change) -> None:
        if change.what == "index":
            self.index_statement(change)
        elif change.what == "table":
            self.table_statement(change)
        elif change.what == "key":
            self.key_statement(change)
        else:
            self.column_statement(change)


def sql_text(changes: list[Change], dialect: str, old_indexes: set[str]) -> str:
    """The statements; empty if there are no changes."""
    writer = Writer(Dialect(dialect), old_indexes)
    for change in changes:
        writer.write(change)
    return "".join([line + "\n" for line in writer.lines])
