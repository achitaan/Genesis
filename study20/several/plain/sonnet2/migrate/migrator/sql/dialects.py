"""What differs between sqlite, PostgreSQL and MySQL."""


class Dialect:
    quote_mark = '"'
    types = {}
    keeps_sizes = True
    booleans = {"true": "1", "false": "0"}

    def quote(self, name):
        return f"{self.quote_mark}{name}{self.quote_mark}"

    def type(self, column_type):
        base, parenthesis, size = column_type.partition("(")
        if parenthesis and self.keeps_sizes:
            return f"{self.types[base]}({size}"
        return self.types[base]

    def value(self, default):
        return self.booleans.get(default, default)

    def definition(self, column, primary=True, references=True):
        """primary=False writes NOT NULL in place of PRIMARY KEY."""
        parts = [self.quote(column.name), self.type(column.type)]
        if column.key and primary:
            parts.append("PRIMARY KEY")
        elif not column.null:
            parts.append("NOT NULL")
        if column.default is not None:
            parts.append(f"DEFAULT {self.value(column.default)}")
        if column.reference and references:
            table, target = column.reference
            parts.append(f"REFERENCES {self.quote(table)} ({self.quote(target)})")
        return " ".join(parts)

    def create_table(self, name, columns):
        definitions = ",\n".join(f"  {self.definition(c)}" for c in columns)
        return [f"CREATE TABLE {self.quote(name)} (", *definitions.split("\n"), ");"]

    def create_index(self, index):
        unique = "UNIQUE " if index.unique else ""
        columns = ", ".join(map(self.quote, index.columns))
        return (f"CREATE {unique}INDEX {self.quote(index.name)} "
                f"ON {self.quote(index.table)} ({columns});")

    def drop_index(self, index):
        return f"DROP INDEX {self.quote(index.name)};"

    def alter_column(self, table, before, after):
        """The statements of an altered column, or None to build the table anew."""
        raise NotImplementedError


class Sqlite(Dialect):
    types = {"int": "INTEGER", "bigint": "INTEGER", "bool": "INTEGER", "text": "TEXT",
             "varchar": "TEXT", "decimal": "NUMERIC", "date": "TEXT", "timestamp": "TEXT"}

    keeps_sizes = False

    def alter_column(self, table, before, after):
        return None


class Postgres(Dialect):
    types = {"int": "INTEGER", "bigint": "BIGINT", "bool": "BOOLEAN", "text": "TEXT",
             "varchar": "VARCHAR", "decimal": "NUMERIC", "date": "DATE",
             "timestamp": "TIMESTAMP"}
    booleans = {"true": "TRUE", "false": "FALSE"}

    def alter_column(self, table, before, after):
        actions = []
        if before.type != after.type:
            actions.append(f"TYPE {self.type(after.type)}")
        if before.null != after.null:
            actions.append("DROP NOT NULL" if after.null else "SET NOT NULL")
        if before.default != after.default:
            actions.append("DROP DEFAULT" if after.default is None
                           else f"SET DEFAULT {self.value(after.default)}")
        prefix = f"ALTER TABLE {self.quote(table)} ALTER COLUMN {self.quote(after.name)}"
        return [f"{prefix} {action};" for action in actions]


class Mysql(Dialect):
    quote_mark = "`"
    types = {"int": "INT", "bigint": "BIGINT", "bool": "TINYINT(1)", "text": "TEXT",
             "varchar": "VARCHAR", "decimal": "DECIMAL", "date": "DATE",
             "timestamp": "DATETIME"}

    def drop_index(self, index):
        return f"DROP INDEX {self.quote(index.name)} ON {self.quote(index.table)};"

    def alter_column(self, table, before, after):
        definition = self.definition(after, primary=False, references=False)
        return [f"ALTER TABLE {self.quote(table)} MODIFY COLUMN {definition};"]


DIALECTS = {"sqlite": Sqlite(), "postgres": Postgres(), "mysql": Mysql()}
