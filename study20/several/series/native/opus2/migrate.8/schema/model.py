"""Tables, columns and indexes."""


def unquoted(text: str) -> str:
    """What a text in `'` stands for; an empty text stays empty."""
    return text[1:-1].replace("''", "'")


def enum_words(kind: str) -> list[str]:
    """The words of an enum type; none for all other types."""
    if not kind.startswith("enum("):
        return []
    return kind[len("enum("):-1].split(",")


class Column:
    """`default`, `ref_table` and `note` are empty where there is none.

    A note is kept as it is written, with its `'`.
    """

    def __init__(self, name: str, kind: str, line: int):
        self.name = name
        self.kind = kind
        self.line = line
        self.key = False
        self.null = False
        self.unique = False
        self.default = ""
        self.ref_table = ""
        self.ref_column = ""
        self.was = ""
        self.note = ""

    def reference(self) -> str:
        """TABLE.COLUMN, or empty."""
        if self.ref_table == "":
            return ""
        return self.ref_table + "." + self.ref_column


class Index:
    """`from_column` marks the index of a `unique` modifier."""

    def __init__(self, unique: bool, columns: list[str], line: int, from_column: bool):
        self.unique = unique
        self.columns = columns
        self.line = line
        self.from_column = from_column

    def name(self, table: str) -> str:
        prefix = "uq_" if self.unique else "ix_"
        return prefix + table + "_" + "_".join(self.columns)

    def identity(self, table: str) -> str:
        """Equal for indexes of the same kind, table and columns."""
        kind = "unique" if self.unique else "index"
        return kind + " " + table + " " + ",".join(self.columns)


class KeyLine:
    """A key over several columns."""

    def __init__(self, columns: list[str], line: int):
        self.columns = columns
        self.line = line


class Table:
    """A table without problems has one key line or one column with `key`."""
    def __init__(self, name: str, was: str, line: int):
        self.name = name
        self.was = was
        self.note = ""
        self.file = 0  # position in the files of the schema
        self.line = line
        self.columns: list[Column] = []
        self.key_lines: list[KeyLine] = []
        self.indexes: list[Index] = []

    def has_column(self, name: str) -> bool:
        for column in self.columns:
            if column.name == name:
                return True
        return False

    def column(self, name: str) -> Column:
        """The first column of that name, which must exist."""
        for column in self.columns:
            if column.name == name:
                return column
        raise KeyError(name)

    def key_columns(self) -> list[str]:
        """The names of the key's columns, in the order of the key."""
        if len(self.key_lines) > 0:
            return self.key_lines[0].columns
        return [column.name for column in self.columns if column.key]


class Schema:
    def __init__(self):
        self.files: list[str] = []  # the names of the files read, in that order
        self.tables: list[Table] = []
        self.by_name: dict[str, Table] = {}

    def add(self, table: Table) -> None:
        self.tables.append(table)
        if table.name not in self.by_name:
            self.by_name[table.name] = table

    def index_identities(self) -> set[str]:
        found: set[str] = set()
        for table in self.tables:
            for index in table.indexes:
                found.add(index.identity(table.name))
        return found
