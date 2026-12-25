"""Writing changes as SQL."""
from migratelib.changes import shared_indexes
from migratelib.dialects import quote
from migratelib.dialects import type_name
from migratelib.dialects import value_text
from migratelib.dialects import word_list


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

    def definition(self, column, with_key=True, with_reference=True):
        text = self.name(column.name) + " " + type_name(self.dialect, column.ctype)
        if column.key and with_key:
            text += " PRIMARY KEY"
        elif not column.null:
            text += " NOT NULL"
        if column.default is not None:
            text += " DEFAULT " + value_text(self.dialect, column.default)
        if column.ref is not None and with_reference:
            text += " " + self.references(column.ref)
        if self.dialect == "mysql" and column.note is not None:
            text += " COMMENT " + column.note
        if self.dialect != "mysql" and column.ctype.base == "enum":
            text += " " + self.check(column)
        return text

    def check(self, column):
        """What keeps an enum column to its words where there is no such type."""
        return "CHECK (" + self.name(column.name) + " IN (" + word_list(column.ctype.words) + "))"

    def references(self, ref):
        return "REFERENCES " + self.name(ref.table) + " (" + self.name(ref.column) + ")"

    def create_table(self, table, name):
        self.lines.append("CREATE TABLE " + self.name(name) + " (")
        parts = [self.definition(column) for column in table.columns]
        for key_line in table.key_lines:
            parts.append("PRIMARY KEY (" + self.name_list(key_line.columns) + ")")
        for position in range(len(parts)):
            comma = "," if position + 1 < len(parts) else ""
            self.lines.append("  " + parts[position] + comma)
        end = ")"
        if self.dialect == "mysql" and table.note is not None:
            end += " COMMENT " + table.note
        self.lines.append(end + ";")

    def add_table(self, table):
        self.create_table(table, table.name)
        if self.dialect != "postgres":
            return
        if table.note is not None:
            self.comment_on_table(table)
        for column in table.columns:
            if column.note is not None:
                self.comment_on_column(table, column)

    def comment_on_table(self, table):
        """postgres: says what the note of the table is now."""
        self.lines.append("COMMENT ON TABLE " + self.name(table.name) + " IS "
                          + (table.note or "NULL") + ";")

    def comment_on_column(self, table, column):
        self.lines.append("COMMENT ON COLUMN " + self.name(table.name) + "." + self.name(column.name)
                          + " IS " + (column.note or "NULL") + ";")

    def alter_table(self, table):
        """The note of a table is all that can be altered about it."""
        if self.dialect == "sqlite":
            self.lines.append("-- note of " + table.name + ": " + (table.note or "none"))
        elif self.dialect == "mysql":
            self.lines.append(self.alter_prefix(table.name) + " COMMENT " + (table.note or "''") + ";")
        else:
            self.comment_on_table(table)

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
        # A column of the key gets the key later, by "add key".
        definition = self.definition(column, with_key=False)
        self.lines.append(self.alter_prefix(table.name) + " ADD COLUMN " + definition + ";")
        if self.dialect == "postgres" and column.note is not None:
            self.comment_on_column(table, column)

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

    def rebuild_once(self, table):
        if table.name not in self.rebuilt:
            self.rebuilt.add(table.name)
            self.rebuild(table)

    def drop_key(self, table):
        if self.dialect == "mysql":
            self.lines.append(self.alter_prefix(table.name) + " DROP PRIMARY KEY;")
        elif self.dialect == "postgres":
            self.drop_constraint(table, table.name + "_pkey")

    def add_key(self, table):
        if self.dialect == "sqlite":
            self.rebuild_once(table)
        else:
            self.lines.append(self.alter_prefix(table.name) + " ADD PRIMARY KEY ("
                              + self.name_list(table.key_columns()) + ");")

    def drop_constraint(self, table, name):
        self.lines.append(self.alter_prefix(table.name) + " DROP CONSTRAINT " + self.name(name) + ";")

    def alter_reference(self, table, before, column):
        constraint = table.name + "_" + column.name + "_fkey"
        if before.ref is not None:
            if self.dialect == "mysql":
                self.lines.append(self.alter_prefix(table.name) + " DROP FOREIGN KEY "
                                  + self.name(constraint) + ";")
            else:
                self.drop_constraint(table, constraint)
        if column.ref is not None:
            self.lines.append(self.alter_prefix(table.name) + " ADD CONSTRAINT "
                              + self.name(constraint) + " FOREIGN KEY (" + self.name(column.name)
                              + ") " + self.references(column.ref) + ";")

    def alter_column(self, change):
        table = change.table
        column = change.column
        if self.dialect == "sqlite":
            # sqlite cannot keep notes, so a new one alone changes nothing there.
            if "note" in change.differs:
                self.lines.append("-- note of " + table.name + "." + column.name + ": "
                                  + (column.note or "none"))
            if any(aspect != "note" for aspect in change.differs):
                self.rebuild_once(table)
            return
        if self.dialect == "mysql":
            if any(aspect != "reference" for aspect in change.differs):
                definition = self.definition(column, with_key=False, with_reference=False)
                self.lines.append(self.alter_prefix(table.name) + " MODIFY COLUMN " + definition + ";")
        else:
            self.alter_postgres(change)
        if "reference" in change.differs:
            self.alter_reference(table, change.old_column, column)
        if self.dialect == "postgres" and "note" in change.differs:
            self.comment_on_column(table, column)

    def alter_postgres_type(self, change, start):
        """An enum is TEXT with a constraint, which is taken off and put on."""
        before = change.old_column.ctype
        after = change.column.ctype
        constraint = change.table.name + "_" + change.column.name + "_check"
        is_enum_change = "enum" in (before.base, after.base)
        if before.base == "enum":
            self.drop_constraint(change.table, constraint)
        if not is_enum_change or type_name(self.dialect, before) != type_name(self.dialect, after):
            self.lines.append(start + "TYPE " + type_name(self.dialect, after) + ";")
        if after.base == "enum":
            self.lines.append(self.alter_prefix(change.table.name) + " ADD CONSTRAINT "
                              + self.name(constraint) + " " + self.check(change.column) + ";")

    def alter_postgres(self, change):
        column = change.column
        start = self.alter_prefix(change.table.name) + " ALTER COLUMN " + self.name(column.name) + " "
        if "type" in change.differs:
            self.alter_postgres_type(change, start)
        if "null" in change.differs:
            self.lines.append(start + ("DROP NOT NULL;" if column.null else "SET NOT NULL;"))
        if "default" in change.differs:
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
            self.add_table(change.table)
        elif kind == "alter table":
            self.alter_table(change.table)
        elif kind == "drop table":
            self.lines.append("DROP TABLE " + self.name(change.name) + ";")
        elif kind == "rename column":
            self.lines.append(self.alter_prefix(change.table.name) + " RENAME COLUMN "
                              + self.name(change.old_column.name) + " TO " + self.name(change.detail) + ";")
        elif kind == "drop key":
            self.drop_key(change.table)
        elif kind == "add key":
            self.add_key(change.table)
        elif kind == "drop column":
            # sqlite cannot drop a column of the key; the rebuilt table is without it.
            if self.dialect == "sqlite" and "key" in change.differs:
                return
            self.lines.append(self.alter_prefix(change.table.name) + " DROP COLUMN "
                              + self.name(change.column.name) + ";")
        elif kind == "add column":
            self.add_column(change.table, change.column)
        else:
            self.alter_column(change)


def sql_lines(dialect, old, changes):
    writer = SqlWriter(dialect, old)
    for change in changes:
        writer.write(change)
    return writer.lines
