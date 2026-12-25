"""The model of a schema."""


def note_text(note):
    """The text itself of a note as written in the file; empty for no note."""
    return note[1:-1].replace("''", "'")


class Place:
    """Where a line stands: the number of its file and of the line in it."""

    def __init__(self, file, line):
        self.file = file
        self.line = line


class ColumnType:
    def __init__(self, base, size, scale, words):
        self.base = base
        self.words = words  # of an enum, in their order; else empty
        self.size = size
        self.scale = scale

    def text(self):
        if self.base == "enum":
            return "enum(" + ",".join(self.words) + ")"
        if self.base == "varchar":
            return "varchar(" + str(self.size) + ")"
        if self.base == "decimal":
            return "decimal(" + str(self.size) + "," + str(self.scale) + ")"
        return self.base


class Reference:
    def __init__(self, table, column):
        self.table = table
        self.column = column

    def text(self):
        return self.table + "." + self.column


class Column:
    def __init__(self, name, ctype, place):
        self.name = name
        self.ctype = ctype
        self.place = place
        self.key = False
        self.null = False
        self.unique = False
        self.default = None
        self.ref = None
        self.was = None
        self.note = ""  # as written, with its quotes


class Index:
    def __init__(self, unique, table, columns, place):
        self.unique = unique
        self.table = table
        self.columns = columns
        self.place = place

    def name(self):
        prefix = "uq_" if self.unique else "ix_"
        return prefix + self.table + "_" + "_".join(self.columns)

    def identity(self):
        """Equal for the same index of two schemas."""
        return ("unique " if self.unique else "index ") + self.table + " " + ",".join(self.columns)


class KeyLine:
    """A line `key NAME, NAME...`: a key of several columns."""

    def __init__(self, columns, place):
        self.columns = columns
        self.place = place


class Table:
    def __init__(self, name, was, place):
        self.name = name
        self.was = was
        self.place = place
        self.note = ""
        self.columns = []
        self.indexes = []
        self.key_lines = []

    def column(self, name):
        """The first column of this name, or None."""
        for column in self.columns:
            if column.name == name:
                return column
        return None

    def key_column(self):
        for column in self.columns:
            if column.key:
                return column
        return None

    def has_key_line(self):
        return len(self.key_lines) > 0

    def key_names(self):
        """The names of the key columns, in a table that has exactly one key."""
        if self.has_key_line():
            return self.key_lines[0].columns
        return [self.key_column().name]

    def in_key(self, column):
        if column.key:
            return True
        return self.has_key_line() and column.name in self.key_lines[0].columns


class Schema:
    def __init__(self):
        self.tables = []
        self.by_name = {}
        self.files = []  # the names of the files, in the order their reading began

    def where(self, place):
        """`FILE:LINE`, as problems begin."""
        return self.files[place.file] + ":" + str(place.line)

    def add(self, table):
        self.tables.append(table)
        if table.name not in self.by_name:
            self.by_name[table.name] = table

    def indexes(self):
        result = []
        for table in self.tables:
            result.extend(table.indexes)
        return result
