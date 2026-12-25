"""SQLite, which cannot alter a column and builds the table anew instead."""

from changes.model import AlterColumn
from sql.base import Dialect


class Sqlite(Dialect):
    types = {
        "int": "INTEGER",
        "bigint": "INTEGER",
        "bool": "INTEGER",
        "text": "TEXT",
        "varchar": "TEXT",
        "decimal": "NUMERIC",
        "date": "TEXT",
        "timestamp": "TEXT",
    }

    def lines(self, changes):
        """Leaves out all but the first altered column of each table."""
        rebuilt = set()
        wanted = []
        for change in changes:
            if isinstance(change, AlterColumn):
                if change.table.name in rebuilt:
                    continue
                rebuilt.add(change.table.name)
            wanted.append(change)
        return super().lines(wanted)

    def alter_column(self, change):
        name = change.table.name
        temporary = f"new_{name}"
        columns = self.quote_list(column.name for column in change.table.columns)
        return [
            *self.create_table(temporary, change.table.columns),
            f"INSERT INTO {self.quote(temporary)} ({columns})"
            f" SELECT {columns} FROM {self.quote(name)};",
            f"DROP TABLE {self.quote(name)};",
            self.alter_table(temporary, f"RENAME TO {self.quote(name)}"),
            *(self.create_index(index) for index in change.kept_indexes),
        ]
