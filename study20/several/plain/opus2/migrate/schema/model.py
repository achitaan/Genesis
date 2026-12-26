"""Tables, columns and indexes."""

from dataclasses import dataclass, field
from typing import NamedTuple


class Type(NamedTuple):
    """A type with its sizes: (N) for varchar, (P, S) for decimal, else ()."""

    name: str
    sizes: tuple = ()

    def __str__(self):
        return f"{self.name}({','.join(map(str, self.sizes))})" if self.sizes else self.name


class Reference(NamedTuple):
    table: str
    column: str

    def __str__(self):
        return f"{self.table}.{self.column}"


class Index(NamedTuple):
    """Indexes are the same if their kind, table and columns are."""

    unique: bool
    table: str
    columns: tuple

    @property
    def name(self):
        return "_".join(("uq" if self.unique else "ix", self.table, *self.columns))


@dataclass
class Column:
    name: str
    type: Type
    line: int
    is_key: bool = False
    null: bool = False
    default: str | None = None  # as written in the file
    reference: Reference | None = None
    was: str | None = None


@dataclass
class Table:
    name: str
    line: int
    was: str | None = None
    columns: list = field(default_factory=list)
    indexes: list = field(default_factory=list)  # in the order of their lines
    index_lines: list = field(default_factory=list)  # the line of each index

    def add_index(self, unique, columns, line):
        self.indexes.append(Index(unique, self.name, tuple(columns)))
        self.index_lines.append(line)

    def column(self, name):
        """The (first) column of this name, or None."""
        return next((column for column in self.columns if column.name == name), None)

    @property
    def key(self):
        return next(column for column in self.columns if column.is_key)


@dataclass
class Schema:
    tables: list = field(default_factory=list)

    def table(self, name):
        """The (first) table of this name, or None."""
        return next((table for table in self.tables if table.name == name), None)
