"""Tables, columns and indexes.

A Schema as read may hold names twice (to be reported by the check); looking a
name up gives the first one.
"""
from dataclasses import dataclass, field
from typing import List, NamedTuple, Optional, Tuple


class Reference(NamedTuple):
    table: str
    column: str

    def __str__(self):
        return f"{self.table}.{self.column}"


@dataclass
class Column:
    name: str
    type: str
    line: int = 0
    key: bool = False
    null: bool = False
    default: Optional[str] = None  # as written
    reference: Optional[Reference] = None
    was: Optional[str] = None


@dataclass(frozen=True)
class Index:
    table: str
    columns: Tuple[str, ...]
    unique: bool
    line: int = field(default=0, compare=False)

    @property
    def name(self):
        return "_".join(["uq" if self.unique else "ix", self.table, *self.columns])


def _first(items, name):
    return next((item for item in items if item.name == name), None)


@dataclass
class Table:
    name: str
    line: int = 0
    was: Optional[str] = None
    columns: List[Column] = field(default_factory=list)
    indexes: List[Index] = field(default_factory=list)

    def column(self, name):
        return _first(self.columns, name)

    @property
    def key(self):
        return next((column for column in self.columns if column.key), None)


@dataclass
class Schema:
    tables: List[Table]

    def __post_init__(self):
        self._by_name = None

    def table(self, name):
        if self._by_name is None:
            self._by_name = {}
            for table in self.tables:
                self._by_name.setdefault(table.name, table)
        return self._by_name.get(name)

    def indexes(self):
        return [index for table in self.tables for index in table.indexes]
