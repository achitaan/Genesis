"""The SQL of a list of changes."""
from changes.change import Change
from schema.model import Column, Index, Table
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
        return text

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
        self.lines.append(");")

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
        if self.dialect.name == "sqlite":
            self.rebuild(change.table)
            return
        if self.dialect.name == "mysql":
            self.modify_column(change)
        else:
            self.alter_parts(change)
        if change.reference_differs:
            self.alter_reference(change)

    def modify_column(self, change: Change) -> None:
        """The way of mysql: the whole definition anew."""
        old = change.previous
        new = change.column
        if old.kind != new.kind or old.null != new.null or old.default != new.default:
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

    def alter_parts(self, change: Change) -> None:
        """The way of postgres: a statement for each thing that differs."""
        table = change.table.name
        old = change.previous
        new = change.column
        start = self.alter_start(table) + "ALTER COLUMN " + self.dialect.quote(new.name) + " "
        if old.kind != new.kind:
            self.lines.append(start + "TYPE " + self.dialect.type_name(new.kind) + ";")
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
            self.create_table(change.table, change.table.name)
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
