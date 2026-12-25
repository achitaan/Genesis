"""A schema: tables with their columns and indexes."""

from dataclasses import dataclass


@dataclass
class Column:
    line: int
    name: str
    type: str  # as written, such as `varchar(40)`
    is_key: bool = False
    is_null: bool = False
    is_unique: bool = False
    default: str = ""  # as written, empty for none
    reference_table: str = ""  # empty if it refers to nothing
    reference_column: str = ""
    former_name: str = ""
    note: str = ""  # as written, empty for none

    def reference(self) -> str:
        """What it refers to as TABLE.COLUMN, or an empty text."""
        if not self.reference_table:
            return ""
        return f"{self.reference_table}.{self.reference_column}"


@dataclass
class Index:
    line: int
    table: str
    columns: list[str]
    is_unique: bool

    def kind(self) -> str:
        return "unique" if self.is_unique else "index"

    def name(self) -> str:
        prefix = "uq" if self.is_unique else "ix"
        return "_".join([prefix, self.table] + self.columns)

    def same_as(self, other: "Index") -> bool:
        return (
            self.is_unique == other.is_unique
            and self.table == other.table
            and self.columns == other.columns
        )


@dataclass
class Table:
    line: int
    name: str
    former_name: str
    columns: list[Column]
    indexes: list[Index]  # in the order of their lines
    note: str = ""  # as written, empty for none

    def find_column(self, name: str) -> Column | None:
        """The first column of this name."""
        for column in self.columns:
            if column.name == name:
                return column
        return None

    def key(self) -> Column:
        """The key; every checked table has one."""
        for column in self.columns:
            if column.is_key:
                return column
        raise ValueError(f"table {self.name} has no key")

    def has_index(self, index: Index) -> bool:
        return any(index.same_as(other) for other in self.indexes)


@dataclass
class Schema:
    tables: list[Table]

    def find_table(self, name: str) -> Table | None:
        """The first table of this name."""
        for table in self.tables:
            if table.name == name:
                return table
        return None

    def has_index(self, index: Index) -> bool:
        return any(table.has_index(index) for table in self.tables)
