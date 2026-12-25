"""PostgreSQL."""

from sql.base import Dialect


class Postgres(Dialect):
    types = {
        "int": "INTEGER",
        "bigint": "BIGINT",
        "bool": "BOOLEAN",
        "text": "TEXT",
        "varchar": "VARCHAR({})",
        "decimal": "NUMERIC({},{})",
        "date": "DATE",
        "timestamp": "TIMESTAMP",
    }
    truth_values = {"true": "TRUE", "false": "FALSE"}

    def alter_column(self, change):
        new = change.new
        actions = []
        if change.type_differs:
            actions.append(f"TYPE {self.type(new.type)}")
        if change.null_differs:
            actions.append("DROP NOT NULL" if new.null else "SET NOT NULL")
        if change.default_differs:
            actions.append(
                "DROP DEFAULT"
                if new.default is None
                else f"SET DEFAULT {self.value(new.default)}"
            )
        start = f"ALTER COLUMN {self.quote(new.name)}"
        return [
            self.alter_table(change.table.name, f"{start} {action}") for action in actions
        ]
