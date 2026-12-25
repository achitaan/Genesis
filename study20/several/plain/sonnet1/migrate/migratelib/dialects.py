"""How the three databases differ."""


class Dialect:
    name = ""
    quote_mark = '"'
    types = {}
    booleans = {"true": "1", "false": "0"}

    def quote(self, name):
        return self.quote_mark + name + self.quote_mark

    def type(self, kind):
        base, bracket, rest = kind.partition("(")
        written = self.types[base]
        if bracket and written.endswith("()"):
            return written[:-2] + "(" + rest
        return written

    def value(self, value):
        return self.booleans.get(value, value)

    def definition(self, column, in_place=False):
        """A column as in CREATE TABLE; in_place is for MODIFY COLUMN."""
        text = "%s %s" % (self.quote(column.name), self.type(column.type))
        if column.key and not in_place:
            text += " PRIMARY KEY"
        elif not column.null:
            text += " NOT NULL"
        if column.default is not None:
            text += " DEFAULT " + self.value(column.default)
        if column.ref and not in_place:
            text += " REFERENCES %s (%s)" % tuple(map(self.quote, column.ref))
        return text

    def drop_index(self, index, table):
        return "DROP INDEX %s;" % self.quote(index)

    def alter_column(self, change):
        """The lines for one altered column."""
        raise NotImplementedError


class Sqlite(Dialect):
    name = "sqlite"
    types = {"int": "INTEGER", "bigint": "INTEGER", "bool": "INTEGER",
             "text": "TEXT", "varchar": "TEXT", "decimal": "NUMERIC",
             "date": "TEXT", "timestamp": "TEXT"}
    rebuilds_tables = True


class Postgres(Dialect):
    name = "postgres"
    types = {"int": "INTEGER", "bigint": "BIGINT", "bool": "BOOLEAN",
             "text": "TEXT", "varchar": "VARCHAR()", "decimal": "NUMERIC()",
             "date": "DATE", "timestamp": "TIMESTAMP"}
    booleans = {"true": "TRUE", "false": "FALSE"}
    rebuilds_tables = False

    def alter_column(self, change):
        start = "ALTER TABLE %s ALTER COLUMN %s " % (
            self.quote(change.table.name), self.quote(change.column.name))
        for attribute, _, new in change.differences:
            if attribute == "type":
                yield start + "TYPE %s;" % self.type(new)
            elif attribute == "null":
                yield start + ("DROP NOT NULL;" if new else "SET NOT NULL;")
            elif new is None:
                yield start + "DROP DEFAULT;"
            else:
                yield start + "SET DEFAULT %s;" % self.value(new)


class Mysql(Dialect):
    name = "mysql"
    quote_mark = "`"
    types = {"int": "INT", "bigint": "BIGINT", "bool": "TINYINT(1)",
             "text": "TEXT", "varchar": "VARCHAR()", "decimal": "DECIMAL()",
             "date": "DATE", "timestamp": "DATETIME"}
    rebuilds_tables = False

    def drop_index(self, index, table):
        return "DROP INDEX %s ON %s;" % (self.quote(index), self.quote(table))

    def alter_column(self, change):
        yield "ALTER TABLE %s MODIFY COLUMN %s;" % (
            self.quote(change.table.name),
            self.definition(change.column, in_place=True))


DIALECTS = {d.name: d for d in (Sqlite(), Postgres(), Mysql())}
