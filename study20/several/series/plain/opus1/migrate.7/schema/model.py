"""A schema: tables with their columns and indexes."""

from dataclasses import dataclass, field


@dataclass(frozen=True, order=True)
class Place:
    """Where something stands; places sort by file and then by line."""

    file: int  # the position of the file in Schema.files
    line: int  # counted from 1


@dataclass
class Column:
    place: Place
    name: str
    type: str  # as written, such as `varchar(40)`
    is_key: bool = False
    is_null: bool = False
    is_unique: bool = False
    default: str = ""  # as written, empty for none
    reference_table: str = ""  # empty if it refers to nothing
    reference_column: str = ""
    former_name: str = ""
    note: str = ""  # as written, with its `'`, empty for none

    def reference(self) -> str:
        """What the column refers to, as T.C; empty for nothing."""
        if not self.reference_table:
            return ""
        return f"{self.reference_table}.{self.reference_column}"


@dataclass
class Index:
    place: Place
    table: str
    columns: list[str]
    is_unique: bool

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
class KeyLine:
    """A key over several columns."""

    place: Place
    columns: list[str]


@dataclass
class Table:
    place: Place
    name: str
    former_name: str
    columns: list[Column]
    indexes: list[Index]  # in the order of their lines
    note: str = ""  # as written, with its `'`, empty for none
    key_lines: list[KeyLine] = field(default_factory=list)  # at most one if checked

    def find_column(self, name: str) -> Column | None:
        """The first column of this name."""
        for column in self.columns:
            if column.name == name:
                return column
        return None

    def key(self) -> list[str]:
        """The names of the key columns of a checked table."""
        if self.key_lines:
            return self.key_lines[0].columns
        return [column.name for column in self.columns if column.is_key]

    def has_index(self, index: Index) -> bool:
        return any(index.same_as(other) for other in self.indexes)


@dataclass
class Schema:
    tables: list[Table]
    files: list[str] = field(default_factory=list)  # in the order in which they were begun

    def find_table(self, name: str) -> Table | None:
        """The first table of this name."""
        for table in self.tables:
            if table.name == name:
                return table
        return None

    def has_index(self, index: Index) -> bool:
        return any(table.has_index(index) for table in self.tables)
