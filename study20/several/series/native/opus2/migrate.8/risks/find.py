"""Finds the changes that can lose data or fail because of existing rows."""
from changes.change import Change
from changes.compare import Comparison
from risks.types import is_safe, missing_words
from schema.model import Table

LOSS = "loss"
FAIL = "fail"


class Risk:
    def __init__(self, level: str, name: str, text: str):
        self.level = level
        self.name = name
        self.text = text


def was_unique(comparison: Comparison, table: Table, columns: list[str]) -> bool:
    """Whether rows of the old form of a table differ in these columns."""
    source = comparison.matching.tables[table.name]
    old = comparison.old.by_name[source]
    names: list[str] = []
    for column in columns:
        full = comparison.matching.columns.get(table.name + "." + column, "")
        if full == "":
            return False
        names.append(full.split(".")[1])
    if names == old.key_columns():
        return True
    for index in old.indexes:
        if index.unique and index.columns == names:
            return True
    return False


def equal_rows(comparison: Comparison, table: Table, columns: list[str]) -> list[Risk]:
    if table.name not in comparison.matching.tables or was_unique(comparison, table, columns):
        return []
    return [Risk(FAIL, table.name, "rows may be equal in " + ", ".join(columns))]


def alter_risks(change: Change) -> list[Risk]:
    old = change.previous
    new = change.column
    risks: list[Risk] = []
    if not is_safe(old.kind, new.kind):
        text = "values of " + old.kind + " may not fit into " + new.kind
        if old.kind.startswith("enum") and new.kind.startswith("enum"):
            text = "rows may have " + ", ".join(missing_words(old.kind, new.kind))
        risks.append(Risk(FAIL, change.name, text))
    if old.null and not new.null:
        risks.append(Risk(FAIL, change.name, "rows may be without a value"))
    if change.reference_differs and new.ref_table != "":
        risks.append(Risk(FAIL, change.name, "values may be missing in " + new.reference()))
    return risks


def risks_of(comparison: Comparison, change: Change) -> list[Risk]:
    what = change.what
    if change.action == "drop" and what == "table":
        return [Risk(LOSS, change.name, "all rows")]
    if change.action == "drop" and what == "column":
        return [Risk(LOSS, change.name, "all values")]
    if change.action == "alter" and what == "column":
        return alter_risks(change)
    if change.action != "add":
        return []
    if what == "column" and not change.column.null and change.column.default == "":
        return [Risk(FAIL, change.name, "no value for old rows")]
    if what == "key":
        return equal_rows(comparison, change.table, change.table.key_columns())
    if what == "index":
        index = change.table.indexes[change.index_position]
        if index.unique:
            return equal_rows(comparison, change.table, index.columns)
    return []


def find_risks(comparison: Comparison) -> list[Risk]:
    """The risks in the order of the changes."""
    risks: list[Risk] = []
    for change in comparison.changes:
        risks.extend(risks_of(comparison, change))
    return risks
