"""SQL for a list of changes, one class per database."""

from changes import ADD, ALTER, DROP, RENAME


class Dialect:
    quote = '"'
    types = {}
    booleans = {"true": "TRUE", "false": "FALSE"}

    def name(self, text):
        return self.quote + text + self.quote

    def names(self, texts):
        return ", ".join(self.name(text) for text in texts)

    def type(self, kind):
        sizes = ",".join(str(size) for size in kind.sizes)
        return self.types[kind.name].replace("#", sizes)

    def value(self, default):
        return self.booleans.get(default, default)

    def column(self, column, full=True):
        words = [self.name(column.name), self.type(column.type)]
        if column.key and full:
            words.append("PRIMARY KEY")
        elif not column.null:
            words.append("NOT NULL")
        if column.default:
            words += ["DEFAULT", self.value(column.default)]
        if column.reference and full:
            table, key = column.reference
            words.append(f"REFERENCES {self.name(table)} ({self.name(key)})")
        return " ".join(words)

    def create_table(self, table, name=None):
        lines = [self.column(column) for column in table.columns]
        lines += [f"PRIMARY KEY ({self.names(key.columns)})" for key in table.key_lines]
        lines = ",\n".join("  " + line for line in lines)
        return f"CREATE TABLE {self.name(name or table.name)} (\n{lines}\n);"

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
        return lines + [f"{start} ADD COLUMN {self.column(column)};"]

    def _statements(self, change):
        place = change.what, change.action
        if place == ("index", DROP):
            return [self.drop_index(change.item)]
        if place == ("index", ADD):
            return [self.create_index(change.item)]
        if place == ("table", RENAME):
            return [f"ALTER TABLE {self.name(change.name)} RENAME TO {self.name(change.detail)};"]
        if place == ("table", ADD):
            return [self.create_table(change.table)]
        if place == ("table", DROP):
            return [f"DROP TABLE {self.name(change.name)};"]
        return self.alter(change) if change.action == ALTER else self._column_change(change)

    def script(self, changes):
        """The lines of an SQL script."""
        text = "\n".join(line for change in changes for line in self._statements(change))
        return text.split("\n") if text else ["-- no changes"]


class Postgres(Dialect):
    types = {"int": "INTEGER", "bigint": "BIGINT", "bool": "BOOLEAN", "text": "TEXT",
             "varchar": "VARCHAR(#)", "decimal": "NUMERIC(#)", "date": "DATE",
             "timestamp": "TIMESTAMP"}

    def alter(self, change):
        old, new = change.old, change.item
        start = f"ALTER TABLE {self.name(change.table.name)} ALTER COLUMN {self.name(new.name)}"
        lines = []
        if old.type != new.type:
            lines.append(f"{start} TYPE {self.type(new.type)};")
        if old.null != new.null:
            lines.append(f"{start} {'DROP' if new.null else 'SET'} NOT NULL;")
        if old.default != new.default:
            lines.append(f"{start} SET DEFAULT {self.value(new.default)};" if new.default
                         else f"{start} DROP DEFAULT;")
        return lines


class Mysql(Dialect):
    quote = "`"
    booleans = {"true": "1", "false": "0"}
    types = {"int": "INT", "bigint": "BIGINT", "bool": "TINYINT(1)", "text": "TEXT",
             "varchar": "VARCHAR(#)", "decimal": "DECIMAL(#)", "date": "DATE",
             "timestamp": "DATETIME"}

    def drop_index(self, index):
        return f"DROP INDEX {self.name(index.name)} ON {self.name(index.table)};"

    def alter(self, change):
        definition = self.column(change.item, full=False)
        return [f"ALTER TABLE {self.name(change.table.name)} MODIFY COLUMN {definition};"]


class Sqlite(Dialect):
    booleans = {"true": "1", "false": "0"}
    types = {"int": "INTEGER", "bigint": "INTEGER", "bool": "INTEGER", "text": "TEXT",
             "varchar": "TEXT", "decimal": "NUMERIC", "date": "TEXT", "timestamp": "TEXT"}

    def script(self, changes):
        """SQLite cannot alter columns: the first alteration rebuilds the table."""
        self.new_indexes = {change.name for change in changes
                            if (change.what, change.action) == ("index", ADD)}
        self.rebuilt = set()
        return super().script(changes)

    def alter(self, change):
        table = change.table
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
