"""How the dialects write names, types and values, and how they alter a column."""


class Dialect:
    """What the dialects have in common."""

    name = ""
    quote = '"'
    truths = {"true": "1", "false": "0"}
    types = {}  # the SQL type for each type name; {0} and {1} stand for the sizes

    def quoted(self, name):
        return f"{self.quote}{name}{self.quote}"

    def quoted_list(self, names):
        return ", ".join(map(self.quoted, names))

    def type(self, column):
        return self.types[column.type.name].format(*column.type.sizes)

    def value(self, default):
        return self.truths.get(default, default)

    def definition(self, column):
        """A column as in CREATE TABLE."""
        text = self._name_and_type(column)
        if column.is_key:
            text += " PRIMARY KEY"
        elif not column.null:
            text += " NOT NULL"
        text += self._default(column)
        if column.reference:
            table, key = column.reference
            text += f" REFERENCES {self.quoted(table)} ({self.quoted(key)})"
        return text

    def _name_and_type(self, column):
        return f"{self.quoted(column.name)} {self.type(column)}"

    def _default(self, column):
        return "" if column.default is None else f" DEFAULT {self.value(column.default)}"

    def create_table(self, table, name=None):
        """Lines that create a table, possibly under another name."""
        *others, last = [f"  {self.definition(column)}" for column in table.columns]
        return [
            f"CREATE TABLE {self.quoted(name or table.name)} (",
            *(line + "," for line in others),
            last,
            ");",
        ]

    def drop_table(self, name):
        return f"DROP TABLE {self.quoted(name)};"

    def rename_table(self, old_name, new_name):
        return f"ALTER TABLE {self.quoted(old_name)} RENAME TO {self.quoted(new_name)};"

    def create_index(self, index):
        kind = "UNIQUE INDEX" if index.unique else "INDEX"
        columns = self.quoted_list(index.columns)
        return f"CREATE {kind} {self.quoted(index.name)} ON {self.quoted(index.table)} ({columns});"

    def drop_index(self, index):
        return f"DROP INDEX {self.quoted(index.name)};"

    def alter_columns(self, table, alterations, kept_indexes):
        """Lines for all AlterColumn changes of a table.

        `kept_indexes` are the indexes of the table that exist before and after the changes.
        """
        raise NotImplementedError


class Sqlite(Dialect):
    name = "sqlite"
    types = {
        "int": "INTEGER", "bigint": "INTEGER", "bool": "INTEGER", "text": "TEXT", "varchar": "TEXT",
        "decimal": "NUMERIC", "date": "TEXT", "timestamp": "TEXT",
    }

    def alter_columns(self, table, alterations, kept_indexes):
        """SQLite cannot alter columns, so the table is built anew."""
        new_name = f"new_{table.name}"
        columns = self.quoted_list(column.name for column in table.columns)
        return [
            *self.create_table(table, new_name),
            f"INSERT INTO {self.quoted(new_name)} ({columns}) SELECT {columns} FROM {self.quoted(table.name)};",
            self.drop_table(table.name),
            self.rename_table(new_name, table.name),
            *map(self.create_index, kept_indexes),
        ]


class Postgres(Dialect):
    name = "postgres"
    truths = {"true": "TRUE", "false": "FALSE"}
    types = {
        "int": "INTEGER", "bigint": "BIGINT", "bool": "BOOLEAN", "text": "TEXT", "varchar": "VARCHAR({0})",
        "decimal": "NUMERIC({0},{1})", "date": "DATE", "timestamp": "TIMESTAMP",
    }

    def alter_columns(self, table, alterations, kept_indexes):
        return [
            f"ALTER TABLE {self.quoted(table.name)} ALTER COLUMN {self.quoted(change.column.name)} {action};"
            for change in alterations
            for action in self._actions(change)
        ]

    def _actions(self, change):
        column = change.column
        if change.type_differs:
            yield f"TYPE {self.type(column)}"
        if change.null_differs:
            yield "DROP NOT NULL" if column.null else "SET NOT NULL"
        if change.default_differs:
            yield "DROP DEFAULT" if column.default is None else f"SET DEFAULT {self.value(column.default)}"


class Mysql(Dialect):
    name = "mysql"
    quote = "`"
    types = {
        "int": "INT", "bigint": "BIGINT", "bool": "TINYINT(1)", "text": "TEXT", "varchar": "VARCHAR({0})",
        "decimal": "DECIMAL({0},{1})", "date": "DATE", "timestamp": "DATETIME",
    }

    def drop_index(self, index):
        return f"DROP INDEX {self.quoted(index.name)} ON {self.quoted(index.table)};"

    def alter_columns(self, table, alterations, kept_indexes):
        return [
            f"ALTER TABLE {self.quoted(table.name)} MODIFY COLUMN {self._modified(change.column)};"
            for change in alterations
        ]

    def _modified(self, column):
        null = "" if column.null else " NOT NULL"
        return self._name_and_type(column) + null + self._default(column)


DIALECTS = {dialect.name: dialect for dialect in (Sqlite(), Postgres(), Mysql())}
