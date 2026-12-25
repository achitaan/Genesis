"""What can go wrong when changes are made to a database that is in use.

The level `loss` means that data goes away, `fail` that the database may refuse
the change because of the rows that exist.
"""

LOSS = "loss"
FAIL = "fail"

# The digits before the point that a whole number can need.
INTEGER_DIGITS = {"int": 10, "bigint": 19}


class Risk:
    def __init__(self, level, name, text):
        self.level = level
        self.name = name
        self.text = text


def missing_words(before, after):
    """The words of an enum that another enum does not have, in their order."""
    return [word for word in before.words if word not in after.words]


def type_risk_text(before, after):
    """What can happen at a change of type that is not safe."""
    if before.base == "enum" and after.base == "enum":
        return "rows may have " + ", ".join(missing_words(before, after))
    return "values of " + before.text() + " may not fit into " + after.text()


def is_safe_type_change(before, after):
    """Whether every value of the type `before` is one of the type `after`."""
    if after.base == "text":
        return True
    if before.base == "enum":
        if after.base == "enum":
            return not missing_words(before, after)
        return after.base == "varchar" and all(len(word) <= after.size for word in before.words)
    if before.base == "date":
        return after.base == "timestamp"
    if after.base == "bigint":
        return before.base == "int"
    if before.base == "varchar" and after.base == "varchar":
        return after.size >= before.size
    if after.base == "decimal":
        digits = after.size - after.scale
        if before.base in INTEGER_DIGITS:
            return digits >= INTEGER_DIGITS[before.base]
        if before.base == "decimal":
            return after.scale >= before.scale and digits >= before.size - before.scale
    return False


def was_unique(before, names, columns):
    """Whether the old table allowed no two rows that are equal in these columns.

    `names` are columns of the new table, `columns` maps them to old ones.
    """
    old_names = [columns.get(name) for name in names]
    if old_names == before.key_columns():
        return True
    return any(index.unique and index.columns == old_names for index in before.indexes)


class RiskFinder:
    def __init__(self, old, matching):
        self.old = old
        self.matching = matching
        self.found = []

    def add(self, level, name, text):
        self.found.append(Risk(level, name, text))

    def may_be_equal(self, table, names):
        """For a new demand that rows of the table differ in these columns."""
        before = self.old.by_name[self.matching.tables[table.name]]
        if not was_unique(before, names, self.matching.columns[table.name]):
            self.add(FAIL, table.name, "rows may be equal in " + ", ".join(names))

    def altered_column(self, change):
        before = change.old_column
        column = change.column
        if "type" in change.differs and not is_safe_type_change(before.ctype, column.ctype):
            self.add(FAIL, change.name, type_risk_text(before.ctype, column.ctype))
        if "null" in change.differs and not column.null:
            self.add(FAIL, change.name, "rows may be without a value")
        if "reference" in change.differs and column.ref is not None:
            self.add(FAIL, change.name, "values may be missing in " + column.ref.text())

    def look_at(self, change):
        kind = change.action + " " + change.what
        if kind == "drop table":
            self.add(LOSS, change.name, "all rows")
        elif kind == "drop column":
            self.add(LOSS, change.name, "all values")
        elif kind == "add column":
            if not change.column.null and change.column.default is None:
                self.add(FAIL, change.name, "no value for old rows")
        elif kind == "alter column":
            self.altered_column(change)
        elif kind == "add key":
            self.may_be_equal(change.table, change.table.key_columns())
        elif kind == "add index":
            if change.index.unique and change.table.name in self.matching.tables:
                self.may_be_equal(change.table, change.index.columns)


def find_risks(old, matching, changes):
    """The risks of the changes from `old`, in the order of the changes."""
    finder = RiskFinder(old, matching)
    for change in changes:
        finder.look_at(change)
    return finder.found
