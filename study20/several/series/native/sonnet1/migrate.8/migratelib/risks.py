"""What could go wrong when the changes are applied to a database in use."""

LOSS = "loss"  # data goes away
FAIL = "fail"  # the database may refuse the change because of its rows


class Risk:
    def __init__(self, level, name, text):
        self.level = level
        self.name = name
        self.text = text


def missing_words(before, after):
    """The words of the enum `before` that the enum `after` does not have."""
    return [word for word in before.words if word not in after.words]


def type_risk_text(before, after):
    """What may go wrong with an unsafe change of type."""
    if before.base == "enum" and after.base == "enum":
        return "rows may have " + ", ".join(missing_words(before, after))
    return "values of " + before.text() + " may not fit into " + after.text()


def is_safe_type_change(before, after):
    """Whether every value of the type `before` fits the type `after`."""
    if after.base == "text":
        return True
    if before.base == "enum" and after.base == "varchar":
        return all([len(word) <= after.size for word in before.words])
    if before.base == "enum" and after.base == "enum":
        return len(missing_words(before, after)) == 0
    if before.base == "int" and after.base == "bigint":
        return True
    if before.base == "date" and after.base == "timestamp":
        return True
    if before.base == "varchar" and after.base == "varchar":
        return after.size >= before.size
    if after.base != "decimal":
        return False
    whole = after.size - after.scale  # the digits before the point
    if before.base == "int":
        return whole >= 10
    if before.base == "bigint":
        return whole >= 19
    if before.base == "decimal":
        return after.scale >= before.scale and whole >= before.size - before.scale
    return False


def alter_risks(change):
    before = change.old_column
    column = change.column
    texts = []
    old_type = before.ctype.text()
    new_type = column.ctype.text()
    if old_type != new_type and not is_safe_type_change(before.ctype, column.ctype):
        texts.append(type_risk_text(before.ctype, column.ctype))
    if before.null and not column.null:
        texts.append("rows may be without a value")
    if change.ref_changed and column.ref is not None:
        texts.append("values may be missing in " + column.ref.text())
    return [Risk(FAIL, change.name, text) for text in texts]


def was_unique(old, matching, table, names):
    """Whether the old form of a kept table already keeps these columns unique."""
    before = old.by_name[matching.tables[table.name]]
    columns = matching.columns[table.name]
    old_names = [columns.get(name, "") for name in names]
    if before.key_names() == old_names:
        return True
    for index in before.indexes:
        if index.unique and index.columns == old_names:
            return True
    return False


def equal_rows_risks(old, matching, table, names):
    """The risk of making columns of a kept table unique."""
    if was_unique(old, matching, table, names):
        return []
    return [Risk(FAIL, table.name, "rows may be equal in " + ", ".join(names))]


def risks_of_change(old, matching, change):
    kind = change.action + " " + change.what
    if kind == "drop table":
        return [Risk(LOSS, change.name, "all rows")]
    if kind == "drop column":
        return [Risk(LOSS, change.name, "all values")]
    if kind == "add column" and not change.column.null and change.column.default is None:
        return [Risk(FAIL, change.name, "no value for old rows")]
    if kind == "alter column":
        return alter_risks(change)
    if kind == "add key":
        return equal_rows_risks(old, matching, change.table, change.table.key_names())
    if kind == "add index" and change.index.unique and change.table.name in matching.tables:
        return equal_rows_risks(old, matching, change.table, change.index.columns)
    return []


def find_risks(old, matching, changes):
    """The risks of the changes from `old`, in the order of the changes."""
    result = []
    for change in changes:
        result.extend(risks_of_change(old, matching, change))
    return result
