"""What the dialects have in common."""

from changes.model import (
    AddColumn, AddIndex, AddTable, AlterColumn, DropColumn, DropIndex, DropTable,
    RenameColumn, RenameTable,
)


class Dialect:
    """Writes changes as lines of SQL; subclasses fill in what differs."""

    quote_mark = '"'
    types = {}  # name of a type -> SQL, with {} for each of its sizes
    truth_values = {"true": "1", "false": "0"}

    def __init__(self):
        self._writers = {
            DropIndex: self.drop_index,
            RenameTable: self.rename_table,
            AddTable: self.add_table,
            RenameColumn: self.rename_column,
            DropColumn: self.drop_column,
            AddColumn: self.add_column,
            AlterColumn: self.alter_column,
            AddIndex: self.add_index,
            DropTable: self.drop_table,
        }

    def lines(self, changes):
        return [
            line for change in changes for line in self._writers[type(change)](change)
        ]

    # Pieces of statements

    def quote(self, name):
        return f"{self.quote_mark}{name}{self.quote_mark}"

    def quote_list(self, names):
        return ", ".join(self.quote(name) for name in names)

    def type(self, type_):
        return self.types[type_.name].format(*type_.sizes)

    def value(self, default):
        return self.truth_values.get(default, default)

    def definition(self, column):
        return self.plain_definition(column, column.key) + self._references(column)

    def plain_definition(self, column, as_key=False):
        """The definition of a column without REFERENCES."""
        text = f"{self.quote(column.name)} {self.type(column.type)}"
        if as_key:
            text += " PRIMARY KEY"
        elif not column.null:
            text += " NOT NULL"
        if column.default is not None:
            text += f" DEFAULT {self.value(column.default)}"
        return text

    def _references(self, column):
        target = column.reference
        if not target:
            return ""
        return f" REFERENCES {self.quote(target.table)} ({self.quote(target.column)})"

    def alter_table(self, name, action):
        return f"ALTER TABLE {self.quote(name)} {action};"

    def create_table(self, name, columns):
        definitions = [f"  {self.definition(column)}," for column in columns]
        definitions[-1] = definitions[-1].removesuffix(",")
        return [f"CREATE TABLE {self.quote(name)} (", *definitions, ");"]

    def create_index(self, index):
        kind = "UNIQUE INDEX" if index.unique else "INDEX"
        return (
            f"CREATE {kind} {self.quote(index.name)}"
            f" ON {self.quote(index.table)} ({self.quote_list(index.columns)});"
        )

    # One method for each kind of change; each returns lines

    def drop_index(self, change):
        return [f"DROP INDEX {self.quote(change.index.name)};"]

    def rename_table(self, change):
        return [self.alter_table(change.old, f"RENAME TO {self.quote(change.new)}")]

    def add_table(self, change):
        return self.create_table(change.table.name, change.table.columns)

    def rename_column(self, change):
        names = f"{self.quote(change.old)} TO {self.quote(change.new)}"
        return [self.alter_table(change.table.name, f"RENAME COLUMN {names}")]

    def drop_column(self, change):
        name = self.quote(change.column.name)
        return [self.alter_table(change.table.name, f"DROP COLUMN {name}")]

    def add_column(self, change):
        column = change.column
        definition = self.definition(column)
        lines = [self.alter_table(change.table.name, f"ADD COLUMN {definition}")]
        if not column.null and column.default is None:
            lines.insert(0, f"-- {change.name} needs a value in every row")
        return lines

    def alter_column(self, change):
        raise NotImplementedError

    def add_index(self, change):
        return [self.create_index(change.index)]

    def drop_table(self, change):
        return [f"DROP TABLE {self.quote(change.table.name)};"]
