"""A schema: tables, columns and indexes."""
from dataclasses import dataclass, field


@dataclass
class Column:
    name: str
    type: str
    line: int
    key: bool = False
    null: bool = False
    unique: bool = False
    default: str = None  # as written
    ref: tuple = None  # (table, column)
    was: str = None


@dataclass
class Index:
    table: str
    columns: tuple
    unique: bool
    line: int

    @property
    def name(self):
        return "_".join(("uq" if self.unique else "ix", self.table)
                        + self.columns)

    @property
    def identity(self):
        return self.table, self.unique, self.columns


@dataclass
class Table:
    name: str
    line: int
    was: str = None
    columns: list = field(default_factory=list)
    indexes: list = field(default_factory=list)  # in line order

    def column(self, name):
        """The first column of that name, or None."""
        return next((c for c in self.columns if c.name == name), None)

    @property
    def key(self):
        return next((c for c in self.columns if c.key), None)


@dataclass
class Schema:
    tables: list = field(default_factory=list)

    def table(self, name):
        """The first table of that name, or None."""
        return next((t for t in self.tables if t.name == name), None)

    def indexes(self):
        return [index for table in self.tables for index in table.indexes]
