"""Writing changes as SQL."""
from migratelib.changes import shared_indexes
from migratelib.dialects import quote
from migratelib.dialects import type_name
from migratelib.dialects import value_text


class SqlWriter:
    """Turns the changes from `old` into statements of one dialect."""

    def __init__(self, dialect, old):
        self.dialect = dialect
        self.old = old
        self.lines = []
        self.rebuilt = set()

    def name(self, text):
        return quote(self.dialect, text)

    def name_list(self, names):
        return ", ".join([self.name(name) for name in names])

    def definition(self, column, in_alter=False):
        text = self.name(column.name) + " " + type_name(self.dialect, column.ctype)
        if column.key and not in_alter:
            text += " PRIMARY KEY"
        elif not column.null:
            text += " NOT NULL"
        if column.default is not None:
            text += " DEFAULT " + value_text(self.dialect, column.default)
        if column.ref is not None and not in_alter:
            text += " REFERENCES " + self.name(column.ref.table) + " (" + self.name(column.ref.column) + ")"
        return text

    def create_table(self, table, name):
        self.lines.append("CREATE TABLE " + self.name(name) + " (")
        parts = [self.definition(column) for column in table.columns]
        for key_line in table.key_lines:
            parts.append("PRIMARY KEY (" + self.name_list(key_line.columns) + ")")
        for position in range(len(parts)):
            comma = "," if position + 1 < len(parts) else ""
            self.lines.append("  " + parts[position] + comma)
        self.lines.append(");")

    def create_index(self, index):
        kind = "UNIQUE INDEX" if index.unique else "INDEX"
        self.lines.append("CREATE " + kind + " " + self.name(index.name()) + " ON "
                          + self.name(index.table) + " (" + self.name_list(index.columns) + ");")

    def drop_index(self, index):
        text = "DROP INDEX " + self.name(index.name())
        if self.dialect == "mysql":
            text += " ON " + self.name(index.table)
        self.lines.append(text + ";")

    def alter_prefix(self, table):
        return "ALTER TABLE " + self.name(table)

    def add_column(self, table, column):
        if not column.null and column.default is None:
            self.lines.append("-- " + table.name + "." + column.name + " needs a value in every row")
        self.lines.append(self.alter_prefix(table.name) + " ADD COLUMN " + self.definition(column) + ";")

    def rebuild(self, table):
        """sqlite cannot alter a column, so the table is made anew."""
        temporary = "new_" + table.name
        self.create_table(table, temporary)
        columns = self.name_list([column.name for column in table.columns])
        self.lines.append("INSERT INTO " + self.name(temporary) + " (" + columns + ") SELECT "
                          + columns + " FROM " + self.name(table.name) + ";")
        self.lines.append("DROP TABLE " + self.name(table.name) + ";")
        self.lines.append(self.alter_prefix(temporary) + " RENAME TO " + self.name(table.name) + ";")
        for index in shared_indexes(self.old, table):
            self.create_index(index)

    def alter_column(self, table, before, column):
        if self.dialect == "sqlite":
            if table.name not in self.rebuilt:
                self.rebuilt.add(table.name)
                self.rebuild(table)
        elif self.dialect == "mysql":
            self.lines.append(self.alter_prefix(table.name) + " MODIFY COLUMN "
                              + self.definition(column, True) + ";")
        else:
            self.alter_postgres(table, before, column)

    def alter_postgres(self, table, before, column):
        start = self.alter_prefix(table.name) + " ALTER COLUMN " + self.name(column.name) + " "
        if before.ctype.text() != column.ctype.text():
            self.lines.append(start + "TYPE " + type_name(self.dialect, column.ctype) + ";")
        if before.null != column.null:
            self.lines.append(start + ("DROP NOT NULL;" if column.null else "SET NOT NULL;"))
        if before.default != column.default:
            if column.default is None:
                self.lines.append(start + "DROP DEFAULT;")
            else:
                self.lines.append(start + "SET DEFAULT " + value_text(self.dialect, column.default) + ";")

    def write(self, change):
        kind = change.action + " " + change.what
        if kind == "drop index":
            self.drop_index(change.index)
        elif kind == "add index":
            self.create_index(change.index)
        elif kind == "rename table":
            self.lines.append(self.alter_prefix(change.name) + " RENAME TO " + self.name(change.detail) + ";")
        elif kind == "add table":
            self.create_table(change.table, change.name)
        elif kind == "drop table":
            self.lines.append("DROP TABLE " + self.name(change.name) + ";")
        elif kind == "rename column":
            self.lines.append(self.alter_prefix(change.table.name) + " RENAME COLUMN "
                              + self.name(change.old_column.name) + " TO " + self.name(change.detail) + ";")
        elif kind == "drop column":
            self.lines.append(self.alter_prefix(change.table.name) + " DROP COLUMN "
                              + self.name(change.column.name) + ";")
        elif kind == "add column":
            self.add_column(change.table, change.column)
        else:
            self.alter_column(change.table, change.old_column, change.column)


def sql_lines(dialect, old, changes):
    writer = SqlWriter(dialect, old)
    for change in changes:
        writer.write(change)
    return writer.lines
