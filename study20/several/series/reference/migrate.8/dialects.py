"""SQL for a list of changes, one class per database."""

from changes import ADD, ALTER, DROP, RENAME


class Dialect:
    quote = '"'
    foreign = "CONSTRAINT"      # what DROP calls a foreign key
    types = {}
    booleans = {"true": "TRUE", "false": "FALSE"}

    def name(self, text):
        return self.quote + text + self.quote

    def names(self, texts):
        return ", ".join(self.name(text) for text in texts)

    def type(self, kind):
        sizes = self.word_list(kind) if kind.words else ",".join(str(size) for size in kind.sizes)
        return self.types[kind.name].replace("#", sizes)

    def value(self, default):
        return self.booleans.get(default, default)

    def column(self, column, key=True, reference=True):
        words = [self.name(column.name), self.type(column.type)]
        if column.key and key:
            words.append("PRIMARY KEY")
        elif not column.null:
            words.append("NOT NULL")
        if column.default:
            words += ["DEFAULT", self.value(column.default)]
        if column.reference and reference:
            words.append(self.references(column))
        words += self.note_words(column)
        if column.type.words:
            words += self.check_words(column)
        return " ".join(words)

    @staticmethod
    def word_list(kind):
        return ", ".join(f"'{word}'" for word in kind.words)

    def check_words(self, column):
        """What a definition says about the values of an enum, besides the type."""
        return [f"CHECK ({self.name(column.name)} IN ({self.word_list(column.type)}))"]

    def note_words(self, item):
        """What a definition says about the note of a column or table."""
        return []

    def created_notes(self, table, columns):
        """Statements for the notes of something new."""
        return []

    def alter_table(self, change):
        raise NotImplementedError

    def references(self, column):
        table, key = column.reference
        return f"REFERENCES {self.name(table)} ({self.name(key)})"

    def drop_key(self, table):
        return [f"ALTER TABLE {self.name(table.name)} DROP CONSTRAINT {self.name(table.name + '_pkey')};"]

    def add_key(self, table):
        return [f"ALTER TABLE {self.name(table.name)} ADD PRIMARY KEY ({self.names(table.key())});"]

    def alter_reference(self, change):
        start, column = f"ALTER TABLE {self.name(change.table.name)}", change.item
        name = self.name(f"{change.table.name}_{column.name}_fkey")
        lines = [f"{start} DROP {self.foreign} {name};"] if change.old.reference else []
        if column.reference:
            lines.append(f"{start} ADD CONSTRAINT {name} FOREIGN KEY ({self.name(column.name)}) "
                         f"{self.references(column)};")
        return lines if change.differs("reference") else []

    def create_table(self, table, name=None):
        lines = [self.column(column) for column in table.columns]
        lines += [f"PRIMARY KEY ({self.names(key.columns)})" for key in table.key_lines]
        lines = ",\n".join("  " + line for line in lines)
        return f"CREATE TABLE {self.name(name or table.name)} (\n{lines}\n{' '.join([')', *self.note_words(table)])};"

    def create_index(self, index):
        unique = "UNIQUE " if index.unique else ""
        return (f"CREATE {unique}INDEX {self.name(index.name)} ON {self.name(index.table)} "
                f"({self.names(index.columns)});")

    def drop_index(self, index):
        return f"DROP INDEX {self.name(index.name)};"

    def alter(self, change):
        raise NotImplementedError

    def _column_change(self, change):
        start = f"ALTER TABLE {self.name(change.table.name)}"
        column = change.item
        if change.action == RENAME:
            return [f"{start} RENAME COLUMN {self.name(change.old.name)} TO {self.name(column.name)};"]
        if change.action == DROP:
            return [f"{start} DROP COLUMN {self.name(column.name)};"]
        lines = [] if column.null or column.default else [
            f"-- {change.name} needs a value in every row"]
        return lines + [f"{start} ADD COLUMN {self.column(column, key=False)};",
                        *self.created_notes(None, [(change.name, column)])]

    def _statements(self, change):
        place = change.what, change.action
        if place == ("index", DROP):
            return [self.drop_index(change.item)]
        if place == ("index", ADD):
            return [self.create_index(change.item)]
        if place == ("key", DROP):
            return self.drop_key(change.table)
        if place == ("key", ADD):
            return self.add_key(change.table)
        if place == ("table", RENAME):
            return [f"ALTER TABLE {self.name(change.name)} RENAME TO {self.name(change.detail)};"]
        if place == ("table", ADD):
            table = change.table
            columns = [(f"{table.name}.{column.name}", column) for column in table.columns]
            return [self.create_table(table), *self.created_notes(table, columns)]
        if place == ("table", ALTER):
            return self.alter_table(change)
        if place == ("table", DROP):
            return [f"DROP TABLE {self.name(change.name)};"]
        return self.alter(change) if change.action == ALTER else self._column_change(change)

    def script(self, changes):
        """The lines of an SQL script."""
        text = "\n".join(line for change in changes for line in self._statements(change))
        return text.split("\n") if text else ["-- no changes"]


class Postgres(Dialect):
    types = {"int": "INTEGER", "bigint": "BIGINT", "bool": "BOOLEAN", "text": "TEXT",
             "varchar": "VARCHAR(#)", "decimal": "NUMERIC(#)", "enum": "TEXT",
             "date": "DATE", "timestamp": "TIMESTAMP"}

    def alter(self, change):
        old, new = change.old, change.item
        start = f"ALTER TABLE {self.name(change.table.name)} ALTER COLUMN {self.name(new.name)}"
        lines = []
        if old.type != new.type:
            lines += self.alter_type(change.table, old.type, new, start)
        if old.null != new.null:
            lines.append(f"{start} {'DROP' if new.null else 'SET'} NOT NULL;")
        if old.default != new.default:
            lines.append(f"{start} SET DEFAULT {self.value(new.default)};" if new.default
                         else f"{start} DROP DEFAULT;")
        lines += self.alter_reference(change)
        return lines + ([self.comment(change.name, new)] if change.differs("note") else [])

    def alter_type(self, table, old, column, start):
        """Change the type, and the check that stands for the words of an enum."""
        change = f"ALTER TABLE {self.name(table.name)}"
        check = self.name(f"{table.name}_{column.name}_check")
        lines = [f"{change} DROP CONSTRAINT {check};"] if old.words else []
        if self.type(old) != self.type(column.type):
            lines.append(f"{start} TYPE {self.type(column.type)};")
        if column.type.words:
            lines.append(f"{change} ADD CONSTRAINT {check} {self.check_words(column)[0]};")
        return lines

    def comment(self, name, item):
        """The statement for the note of `table` or `table.column`."""
        what = "COLUMN" if "." in name else "TABLE"
        place = ".".join(self.name(part) for part in name.split("."))
        return f"COMMENT ON {what} {place} IS {item.note or 'NULL'};"

    def created_notes(self, table, columns):
        items = ([(table.name, table)] if table else []) + columns
        return [self.comment(name, item) for name, item in items if item.note]

    def alter_table(self, change):
        return [self.comment(change.name, change.item)]


class Mysql(Dialect):
    quote = "`"
    foreign = "FOREIGN KEY"
    booleans = {"true": "1", "false": "0"}
    types = {"int": "INT", "bigint": "BIGINT", "bool": "TINYINT(1)", "text": "TEXT",
             "varchar": "VARCHAR(#)", "decimal": "DECIMAL(#)", "enum": "ENUM(#)",
             "date": "DATE", "timestamp": "DATETIME"}

    def drop_index(self, index):
        return f"DROP INDEX {self.name(index.name)} ON {self.name(index.table)};"

    def check_words(self, column):
        return []

    def note_words(self, item):
        return ["COMMENT", item.note] if item.note else []

    def alter_table(self, change):
        note = change.item.note or "''"
        return [f"ALTER TABLE {self.name(change.name)} COMMENT {note};"]

    def alter(self, change):
        definition = self.column(change.item, key=False, reference=False)
        lines = [f"ALTER TABLE {self.name(change.table.name)} MODIFY COLUMN {definition};"]
        if not change.differs("type", "null", "default", "note"):
            lines = []
        return lines + self.alter_reference(change)

    def drop_key(self, table):
        return [f"ALTER TABLE {self.name(table.name)} DROP PRIMARY KEY;"]


class Sqlite(Dialect):
    booleans = {"true": "1", "false": "0"}
    types = {"int": "INTEGER", "bigint": "INTEGER", "bool": "INTEGER", "text": "TEXT",
             "varchar": "TEXT", "decimal": "NUMERIC", "enum": "TEXT",
             "date": "TEXT", "timestamp": "TEXT"}

    def script(self, changes):
        """SQLite cannot alter columns or keys: the first such change rebuilds the table."""
        self.new_indexes = {change.name for change in changes
                            if (change.what, change.action) == ("index", ADD)}
        self.rebuilt = set()
        dropped_keys = {(change.table.name, name) for change in changes
                        if (change.what, change.action) == ("key", DROP) for name in change.item}
        return super().script([
            change for change in changes if (change.what, change.action) != ("column", DROP)
            or (change.table.name, change.item.name) not in dropped_keys])

    def drop_key(self, table):
        return []

    def add_key(self, table):
        return self.rebuild(table)

    def alter(self, change):
        lines = self.alter_table(change) if change.differs("note") else []
        if change.differs("type", "null", "default", "reference"):
            lines += self.rebuild(change.table)
        return lines

    def alter_table(self, change):
        return [f"-- note of {change.name}: {change.item.note or 'none'}"]

    def rebuild(self, table):
        """Build the table anew in its new form, once."""
        if table.name in self.rebuilt:
            return []
        self.rebuilt.add(table.name)
        copy, columns = "new_" + table.name, self.names(column.name for column in table.columns)
        lines = [
            self.create_table(table, copy),
            f"INSERT INTO {self.name(copy)} ({columns}) SELECT {columns} FROM {self.name(table.name)};",
            f"DROP TABLE {self.name(table.name)};",
            f"ALTER TABLE {self.name(copy)} RENAME TO {self.name(table.name)};",
        ]
        return lines + [self.create_index(index) for index in table.indexes
                        if index.name not in self.new_indexes]


DIALECTS = {"sqlite": Sqlite(), "postgres": Postgres(), "mysql": Mysql()}
