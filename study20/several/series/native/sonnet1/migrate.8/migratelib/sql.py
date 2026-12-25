"""Writing changes as SQL."""
from migratelib.changes import differences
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

    def definition(self, column, primary=True, references=True):
        text = self.name(column.name) + " " + type_name(self.dialect, column.ctype)
        if column.key and primary:
            text += " PRIMARY KEY"
        elif not column.null:
            text += " NOT NULL"
        if column.default is not None:
            text += " DEFAULT " + value_text(self.dialect, column.default)
        if column.ref is not None and references:
            text += " REFERENCES " + self.name(column.ref.table) + " (" + self.name(column.ref.column) + ")"
        if column.note != "" and self.dialect == "mysql":
            text += " COMMENT " + column.note
        if column.ctype.base == "enum" and self.dialect != "mysql":
            text += " " + self.check_of(column)
        return text

    def check_of(self, column):
        """The constraint that keeps an enum to its words, where there is no such type."""
        return "CHECK (" + self.name(column.name) + " IN " + word_list(column.ctype.words) + ")"

    def create_table(self, table, name):
        self.lines.append("CREATE TABLE " + self.name(name) + " (")
        parts = [self.definition(column) for column in table.columns]
        for key_line in table.key_lines:
            parts.append("PRIMARY KEY (" + self.name_list(key_line.columns) + ")")
        for position in range(len(parts)):
            comma = "," if position + 1 < len(parts) else ""
            self.lines.append("  " + parts[position] + comma)
        if table.note != "" and self.dialect == "mysql":
            self.lines.append(") COMMENT " + table.note + ";")
        else:
            self.lines.append(");")

    def add_table(self, table):
        """In postgres the notes of a new table have statements of their own."""
        self.create_table(table, table.name)
        if self.dialect == "postgres":
            if table.note != "":
                self.comment_on_table(table)
            for column in table.columns:
                if column.note != "":
                    self.comment_on_column(table, column)

    def comment_on_table(self, table):
        note = "NULL" if table.note == "" else table.note
        self.lines.append("COMMENT ON TABLE " + self.name(table.name) + " IS " + note + ";")

    def comment_on_column(self, table, column):
        note = "NULL" if column.note == "" else column.note
        self.lines.append("COMMENT ON COLUMN " + self.name(table.name) + "."
                          + self.name(column.name) + " IS " + note + ";")

    def alter_table_note(self, table):
        if self.dialect == "postgres":
            self.comment_on_table(table)
        elif self.dialect == "mysql":
            note = "''" if table.note == "" else table.note
            self.lines.append(self.alter_prefix(table.name) + " COMMENT " + note + ";")
        else:
            note = "none" if table.note == "" else table.note
            self.lines.append("-- note of " + table.name + ": " + note)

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
        self.lines.append(self.alter_prefix(table.name) + " ADD COLUMN "
                          + self.definition(column, primary=False) + ";")
        if column.note != "" and self.dialect == "postgres":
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

    def alter_column(self, change):
        table = change.table
        before = change.old_column
        column = change.column
        differs = len(differences(before, column)) > 0
        if self.dialect == "sqlite":
            if change.note_changed:
                note = "none" if column.note == "" else column.note
                self.lines.append("-- note of " + table.name + "." + column.name + ": " + note)
            if differs or change.ref_changed:
                self.rebuild_once(table)
            return
        if self.dialect == "mysql":
            if differs or change.note_changed:
                self.lines.append(self.alter_prefix(table.name) + " MODIFY COLUMN "
                                  + self.definition(column, False, False) + ";")
        else:
            self.alter_postgres(table, before, column)
        if change.ref_changed:
            self.alter_reference(table, before, column)
        if change.note_changed and self.dialect == "postgres":
            self.comment_on_column(table, column)

    def alter_reference(self, table, before, column):
        constraint = self.name(table.name + "_" + column.name + "_fkey")
        if before.ref is not None:
            kind = "FOREIGN KEY" if self.dialect == "mysql" else "CONSTRAINT"
            self.lines.append(self.alter_prefix(table.name) + " DROP " + kind + " " + constraint + ";")
        if column.ref is not None:
            self.lines.append(self.alter_prefix(table.name) + " ADD CONSTRAINT " + constraint
                              + " FOREIGN KEY (" + self.name(column.name) + ") REFERENCES "
                              + self.name(column.ref.table) + " (" + self.name(column.ref.column)
                              + ");")

    def drop_key(self, table):
        """In sqlite the key goes when the table is built anew."""
        if self.dialect == "mysql":
            self.lines.append(self.alter_prefix(table.name) + " DROP PRIMARY KEY;")
        elif self.dialect == "postgres":
            self.lines.append(self.alter_prefix(table.name) + " DROP CONSTRAINT "
                              + self.name(table.name + "_pkey") + ";")

    def add_key(self, table):
        if self.dialect == "sqlite":
            self.rebuild_once(table)
        else:
            self.lines.append(self.alter_prefix(table.name) + " ADD PRIMARY KEY ("
                              + self.name_list(table.key_names()) + ");")

    def alter_postgres(self, table, before, column):
        start = self.alter_prefix(table.name) + " ALTER COLUMN " + self.name(column.name) + " "
        if before.ctype.text() != column.ctype.text():
            if before.ctype.base == "enum" or column.ctype.base == "enum":
                self.alter_enum_postgres(table, before, column)
            else:
                self.lines.append(start + "TYPE " + type_name(self.dialect, column.ctype) + ";")
        if before.null != column.null:
            self.lines.append(start + ("DROP NOT NULL;" if column.null else "SET NOT NULL;"))
        if before.default != column.default:
            if column.default is None:
                self.lines.append(start + "DROP DEFAULT;")
            else:
                self.lines.append(start + "SET DEFAULT " + value_text(self.dialect, column.default) + ";")

    def alter_enum_postgres(self, table, before, column):
        """A change of type from or to an enum, which has a constraint."""
        start = self.alter_prefix(table.name)
        constraint = self.name(table.name + "_" + column.name + "_check")
        if before.ctype.base == "enum":
            self.lines.append(start + " DROP CONSTRAINT " + constraint + ";")
        new_type = type_name(self.dialect, column.ctype)
        if type_name(self.dialect, before.ctype) != new_type:
            self.lines.append(start + " ALTER COLUMN " + self.name(column.name) + " TYPE " + new_type + ";")
        if column.ctype.base == "enum":
            self.lines.append(start + " ADD CONSTRAINT " + constraint + " " + self.check_of(column) + ";")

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
            self.alter_table_note(change.table)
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
            if self.dialect != "sqlite" or not change.in_old_key:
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
