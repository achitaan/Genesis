"""Tables, columns and indexes."""

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Type:
    name: str
    sizes: tuple = ()

    def __str__(self):
        sizes = ",".join(str(size) for size in self.sizes)
        return f"{self.name}({sizes})" if sizes else self.name


@dataclass
class Column:
    name: str
    type: Type
    line: int
    key: bool = False
    null: bool = False
    default: str = None         # as written, strings with their quotes
    reference: tuple = None     # (table, column)
    was: str = None
    note: str = None            # as written, with its quotes


@dataclass
class Index:
    table: str
    columns: list
    unique: bool
    line: int

    @property
    def name(self):
        return "_".join(["uq" if self.unique else "ix", self.table] + self.columns)

    def same(self, other):
        return (self.name, self.table, self.columns) == (other.name, other.table, other.columns)


@dataclass
class KeyLine:
    """A key over several columns."""
    columns: list
    line: int


@dataclass
class Table:
    name: str
    line: int
    was: str = None
    note: str = None
    columns: list = field(default_factory=list)
    indexes: list = field(default_factory=list)
    key_lines: list = field(default_factory=list)

    def column(self, name):
        return next((column for column in self.columns if column.name == name), None)

    def key(self):
        """The names of the key columns."""
        if self.key_lines:
            return self.key_lines[0].columns
        return [column.name for column in self.columns if column.key]

    def has_index(self, index):
        return any(index.same(other) for other in self.indexes)

    def needs(self):
        """Names of the other tables that this one refers to."""
        return {c.reference[0] for c in self.columns if c.reference} - {self.name}


@dataclass
class Schema:
    tables: list = field(default_factory=list)

    def table(self, name):
        return next((table for table in self.tables if table.name == name), None)


def by_dependence(tables):
    """Order tables so that each comes after those of the list it refers to."""
    waiting, ordered = list(tables), []
    while waiting:
        names = {table.name for table in waiting}
        ready = next(table for table in waiting if not table.needs() & names)
        waiting.remove(ready)
        ordered.append(ready)
    return ordered
