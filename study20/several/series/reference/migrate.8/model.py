"""Tables, columns and indexes."""

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Type:
    name: str
    sizes: tuple = ()           # numbers, or the words of an enum

    @property
    def words(self):
        return self.sizes if self.name == "enum" else ()

    def __str__(self):
        sizes = ",".join(str(size) for size in self.sizes)
        return f"{self.name}({sizes})" if sizes else self.name


@dataclass(frozen=True, order=True)
class Place:
    """A line of a schema file; places sort by file, then by line."""
    file: int               # number of the file in the order of reading
    line: int
    path: str

    def __str__(self):
        return f"{self.path}:{self.line}"


@dataclass
class Column:
    name: str
    type: Type
    line: Place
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
    line: Place

    @property
    def name(self):
        return "_".join(["uq" if self.unique else "ix", self.table] + self.columns)

    def same(self, other):
        return (self.name, self.table, self.columns) == (other.name, other.table, other.columns)


@dataclass
class KeyLine:
    """A key over several columns."""
    columns: list
    line: Place


@dataclass
class Table:
    name: str
    line: Place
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
    files: list = field(default_factory=list)       # their paths in the order of reading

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
