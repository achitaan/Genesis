"""What a schema file describes."""

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Type:
    """A column type; sizes are the numbers in its parentheses."""

    name: str
    sizes: tuple = ()

    def __str__(self):
        if not self.sizes:
            return self.name
        return f"{self.name}({','.join(map(str, self.sizes))})"


@dataclass(frozen=True)
class Reference:
    table: str
    column: str

    def __str__(self):
        return f"{self.table}.{self.column}"


@dataclass
class Column:
    name: str
    type: Type
    line: int
    key: bool = False
    null: bool = False
    default: str | None = None  # as written in the file
    reference: Reference | None = None
    was: str | None = None


@dataclass(frozen=True)
class Index:
    table: str
    columns: tuple
    unique: bool
    line: int = field(compare=False)

    @property
    def name(self):
        prefix = "uq" if self.unique else "ix"
        return "_".join([prefix, self.table, *self.columns])


@dataclass
class Table:
    name: str
    line: int
    was: str | None = None
    columns: list = field(default_factory=list)
    indexes: list = field(default_factory=list)  # `unique` columns included

    def column(self, name):
        """The first column of this name, or None."""
        return next((column for column in self.columns if column.name == name), None)

    @property
    def key(self):
        return next(column for column in self.columns if column.key)

    def referred_tables(self):
        """The names of the other tables that this one refers to."""
        return {
            column.reference.table for column in self.columns if column.reference
        } - {self.name}


@dataclass
class Schema:
    tables: list = field(default_factory=list)

    def table(self, name):
        """The first table of this name, or None."""
        return next((table for table in self.tables if table.name == name), None)

    def indexes(self):
        return [index for table in self.tables for index in table.indexes]
