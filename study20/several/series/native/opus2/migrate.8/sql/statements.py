"""The SQL of a list of changes."""
from changes.change import Change, values_differ
from changes.compare import Comparison
from schema.model import Column, Index, Table, enum_words
from sql.dialects import Dialect


def or_other(text: str, other: str) -> str:
    return text if text != "" else other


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
        if self.dialect.name != "mysql" and len(enum_words(column.kind)) > 0:
            text += " " + self.word_check(column)
        return text

    def word_check(self, column: Column) -> str:
        """What postgres and sqlite have in place of an enum type."""
        return ("CHECK (" + self.dialect.quote(column.name) + " IN ("
                + self.dialect.word_list(enum_words(column.kind)) + "))")

    def references(self, column: Column) -> str:
        return ("REFERENCES " + self.dialect.quote(column.ref_table) + " ("
                + self.dialect.quote(column.ref_column) + ")")

    def alter_start(self, table: str) -> str:
        return "ALTER TABLE " + self.dialect.quote(table) + " "

    def primary_key(self, columns: list[str]) -> str:
        return "PRIMARY KEY (" + self.dialect.quote_list(columns) + ")"

    def create_table(self, table: Table, name: str) -> None:
        self.lines.append("CREATE TABLE " + self.dialect.quote(name) + " (")
        parts = [self.definition(column, True, True) for column in table.columns]
        for key_line in table.key_lines:
            parts.append(self.primary_key(key_line.columns))
        self.lines.append(",\n".join(["  " + part for part in parts]))
        if table.note != "" and self.dialect.name == "mysql":
            self.lines.append(") COMMENT " + table.note + ";")
        else:
            self.lines.append(");")

    def table_comment(self, table: Table) -> None:
        """What postgres does for the note of a table."""
        self.lines.append("COMMENT ON TABLE " + self.dialect.quote(table.name) + " IS "
                          + or_other(table.note, "NULL") + ";")

    def column_comment(self, table: str, column: Column) -> None:
        self.lines.append("COMMENT ON COLUMN " + self.dialect.quote(table) + "."
                          + self.dialect.quote(column.name) + " IS "
                          + or_other(column.note, "NULL") + ";")

    def add_table(self, table: Table) -> None:
        self.create_table(table, table.name)
        if self.dialect.name != "postgres":
            return
        if table.note != "":
            self.table_comment(table)
        for column in table.columns:
            if column.note != "":
                self.column_comment(table.name, column)

    def alter_table(self, table: Table) -> None:
        """Changes the note of a table."""
        if self.dialect.name == "postgres":
            self.table_comment(table)
        elif self.dialect.name == "mysql":
            self.lines.append(self.alter_start(table.name) + "COMMENT "
                              + or_other(table.note, "''") + ";")
        else:
            self.lines.append("-- note of " + table.name + ": " + or_other(table.note, "none"))

    def create_index(self, table: str, index: Index) -> None:
        kind = "UNIQUE INDEX " if index.unique else "INDEX "
        self.lines.append("CREATE " + kind + self.dialect.quote(index.name(table)) + " ON "
                          + self.dialect.quote(table) + " ("
                          + self.dialect.quote_list(index.columns) + ");")

    def rebuild(self, table: Table) -> None:
        """What sqlite does in place of altering a column or the key."""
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
        column = change.column
        note_differs = change.previous.note != column.note
        if self.dialect.name == "sqlite":
            if note_differs:
                self.lines.append("-- note of " + change.table.name + "." + column.name + ": "
                                  + or_other(column.note, "none"))
            if values_differ(change.previous, column) or change.reference_differs:
                self.rebuild(change.table)
            return
        if self.dialect.name == "mysql":
            self.modify_column(change)
        else:
            self.alter_parts(change)
        if change.reference_differs:
            self.alter_reference(change)
        if note_differs and self.dialect.name == "postgres":
            self.column_comment(change.table.name, column)

    def modify_column(self, change: Change) -> None:
        """The way of mysql: the whole definition anew."""
        old = change.previous
        new = change.column
        if values_differ(old, new) or old.note != new.note:
            self.lines.append(self.alter_start(change.table.name) + "MODIFY COLUMN "
                              + self.definition(new, False, False) + ";")

    def alter_reference(self, change: Change) -> None:
        column = change.column
        start = self.alter_start(change.table.name)
        name = self.dialect.quote(change.table.name + "_" + column.name + "_fkey")
        if change.previous.ref_table != "":
            word = "FOREIGN KEY " if self.dialect.name == "mysql" else "CONSTRAINT "
            self.lines.append(start + "DROP " + word + name + ";")
        if column.ref_table != "":
            self.lines.append(start + "ADD CONSTRAINT " + name + " FOREIGN KEY ("
                              + self.dialect.quote(column.name) + ") "
                              + self.references(column) + ";")

    def alter_type(self, change: Change, start: str) -> None:
        """The way of postgres, where an enum is a text with a check."""
        table = change.table.name
        new = change.column
        old_kind = change.previous.kind
        was_enum = len(enum_words(old_kind)) > 0
        is_enum = len(enum_words(new.kind)) > 0
        name = self.dialect.quote(table + "_" + new.name + "_check")
        if was_enum:
            self.lines.append(self.alter_start(table) + "DROP CONSTRAINT " + name + ";")
        type_name = self.dialect.type_name(new.kind)
        same_type = type_name == self.dialect.type_name(old_kind)
        if not same_type or not (was_enum or is_enum):
            self.lines.append(start + "TYPE " + type_name + ";")
        if is_enum:
            self.lines.append(self.alter_start(table) + "ADD CONSTRAINT " + name + " "
                              + self.word_check(new) + ";")

    def alter_parts(self, change: Change) -> None:
        """The way of postgres: a statement for each thing that differs."""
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

    def key_statement(self, change: Change) -> None:
        table = change.table.name
        if self.dialect.name == "sqlite":
            if change.action == "add":
                self.rebuild(change.table)
        elif change.action == "add":
            self.lines.append(self.alter_start(table) + "ADD "
                              + self.primary_key(change.table.key_columns()) + ";")
        elif self.dialect.name == "mysql":
            self.lines.append(self.alter_start(table) + "DROP PRIMARY KEY;")
        else:
            self.lines.append(self.alter_start(table) + "DROP CONSTRAINT "
                              + self.dialect.quote(table + "_pkey") + ";")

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
            self.alter_table(change.table)
        elif change.action == "drop":
            self.lines.append("DROP TABLE " + self.dialect.quote(change.table.name) + ";")
        else:
            self.lines.append(self.alter_start(change.old_name) + "RENAME TO "
                              + self.dialect.quote(change.detail) + ";")

    def column_statement(self, change: Change) -> None:
        table = change.table.name
        column = change.column
        if change.action == "rename":
            self.lines.append(self.alter_start(table) + "RENAME COLUMN "
                              + self.dialect.quote(change.old_name) + " TO "
                              + self.dialect.quote(column.name) + ";")
        elif change.action == "drop":
            if change.was_key and self.dialect.name == "sqlite":
                return  # the table is built anew, because its key changes
            self.lines.append(self.alter_start(table) + "DROP COLUMN "
                              + self.dialect.quote(column.name) + ";")
        elif change.action == "add":
            if not column.null and column.default == "":
                self.lines.append("-- " + table + "." + column.name
                                  + " needs a value in every row")
            self.lines.append(self.alter_start(table) + "ADD COLUMN "
                              + self.definition(column, False, True) + ";")
            if column.note != "" and self.dialect.name == "postgres":
                self.column_comment(table, column)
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


def comparison_sql(comparison: Comparison, dialect: str) -> str:
    """The statements of all changes; empty if there are none."""
    writer = Writer(Dialect(dialect), comparison.old.index_identities())
    for change in comparison.changes:
        writer.write(change)
    return "".join([line + "\n" for line in writer.lines])
