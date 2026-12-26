"""MySQL."""

from sql.base import Dialect


class MySql(Dialect):
    quote_mark = "`"
    types = {
        "int": "INT",
        "bigint": "BIGINT",
        "bool": "TINYINT(1)",
        "text": "TEXT",
        "varchar": "VARCHAR({})",
        "decimal": "DECIMAL({},{})",
        "date": "DATE",
        "timestamp": "DATETIME",
    }

    def drop_index(self, change):
        index = change.index
        return [f"DROP INDEX {self.quote(index.name)} ON {self.quote(index.table)};"]

    def alter_column(self, change):
        definition = self.plain_definition(change.new)
        return [self.alter_table(change.table.name, f"MODIFY COLUMN {definition}")]
