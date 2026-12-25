"""The model of a schema."""


class ColumnType:
    def __init__(self, base, size, scale, words=()):
        self.words = list(words)  # of an enum, in their order
        self.base = base
        self.size = size
        self.scale = scale

    def text(self):
        if self.base == "varchar":
            return "varchar(" + str(self.size) + ")"
        if self.base == "enum":
            return "enum(" + ",".join(self.words) + ")"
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
    def __init__(self, name, ctype, line):
        self.name = name
        self.ctype = ctype
        self.line = line
        self.key = False
        self.null = False
        self.unique = False
        self.default = None
        self.ref = None
        self.was = None
        self.note = None  # as in the file, in its quotes


class Index:
    def __init__(self, unique, table, columns, line):
        self.unique = unique
        self.table = table
        self.columns = columns
        self.line = line

    def name(self):
        prefix = "uq_" if self.unique else "ix_"
        return prefix + self.table + "_" + "_".join(self.columns)

    def identity(self):
        """Equal for the same index of two schemas."""
        return ("unique " if self.unique else "index ") + self.table + " " + ",".join(self.columns)


class KeyLine:
    """A line `key a, b`: a key of two or more columns."""

    def __init__(self, columns, line):
        self.columns = columns
        self.line = line


class Table:
    def __init__(self, name, was, line):
        self.name = name
        self.was = was
        self.note = None  # as in the file, in its quotes
        self.line = line
        self.columns = []
        self.indexes = []
        self.key_lines = []  # a table of a schema without problems has at most one
        self.source = 0  # which of the schema's files the table and its lines are in

    def column(self, name):
        """The first column of this name, or None."""
        for column in self.columns:
            if column.name == name:
                return column
        return None

    def key_columns(self):
        """The names of the columns of the key, in the order written."""
        if self.key_lines:
            return self.key_lines[0].columns
        return [column.name for column in self.columns if column.key]


class Schema:
    def __init__(self):
        self.tables = []
        self.by_name = {}
        self.files = []  # names of the files, in the order their reading began

    def add(self, table):
        self.tables.append(table)
        if table.name not in self.by_name:
            self.by_name[table.name] = table

    def indexes(self):
        result = []
        for table in self.tables:
            result.extend(table.indexes)
        return result
