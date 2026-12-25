"""Tables, columns and indexes."""


class Reference:
    """Points to the key of a table."""

    def __init__(self, table: str, column: str) -> None:
        self.table = table
        self.column = column


class Column:
    def __init__(self, name: str, type_name: str, line: int) -> None:
        self.name = name
        self.type = type_name
        self.line = line
        self.key = False
        self.null = False
        self.default = ""  # as written in the file; empty if there is none
        self.reference: Reference | None = None
        self.was = ""
        self.note = ""  # as written in the file, with its quotes


class Index:
    def __init__(self, table: str, unique: bool, columns: list[str], line: int) -> None:
        self.table = table
        self.unique = unique
        self.columns = columns
        self.line = line

    def name(self) -> str:
        prefix = "uq_" if self.unique else "ix_"
        return prefix + self.table + "_" + "_".join(self.columns)

    def identity(self) -> str:
        """Equal for two indexes that are the same in two schemas."""
        kind = "unique " if self.unique else "index "
        return kind + self.table + " " + ",".join(self.columns)


class KeyLine:
    """A line `key a, b`: a key of several columns."""

    def __init__(self, columns: list[str], line: int) -> None:
        self.columns = columns
        self.line = line


class Table:
    def __init__(self, name: str, was: str, line: int) -> None:
        self.name = name
        self.was = was
        self.line = line
        self.note = ""  # as written in the file, with its quotes
        self.columns: list[Column] = []
        self.indexes: list[Index] = []
        self.key_lines: list[KeyLine] = []
        self.file = 0  # the place of its file in Schema.files

    def find(self, name: str) -> Column | None:
        """The first column of this name."""
        for column in self.columns:
            if column.name == name:
                return column
        return None

    def key_columns(self) -> list[str]:
        """The names of the columns of the key, in the order of the key."""
        if self.key_lines:
            return self.key_lines[0].columns
        return [column.name for column in self.columns if column.key]

    def referred_tables(self) -> list[str]:
        """The names of the other tables to which this one refers."""
        names: list[str] = []
        for column in self.columns:
            reference = column.reference
            if reference is not None and reference.table != self.name:
                names.append(reference.table)
        return names


class Schema:
    def __init__(self) -> None:
        self.tables: list[Table] = []
        # The names of the files, in the order in which their reading began.
        self.files: list[str] = []

    def find(self, name: str) -> Table | None:
        """The first table of this name."""
        for table in self.tables:
            if table.name == name:
                return table
        return None

    def index_identities(self) -> set[str]:
        return {index.identity() for table in self.tables for index in table.indexes}
