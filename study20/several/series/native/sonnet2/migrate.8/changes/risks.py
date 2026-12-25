"""What may go wrong when the changes are made in a database with rows."""

from changes.change import Change
from changes.compare import Comparison
from changes.differences import reference_name
from changes.safety import is_safe_type_change, missing_words
from schema.words import enum_words


class Risk:
    """The level is `loss` or `fail`."""

    def __init__(self, level: str, name: str, text: str) -> None:
        self.level = level
        self.name = name
        self.text = text


def find_risks(comparison: Comparison, changes: list[Change]) -> list[Risk]:
    """The risks of the changes, in their order."""
    risks: list[Risk] = []
    for change in changes:
        if change.action == "drop" and change.what == "table":
            risks.append(Risk("loss", change.name, "all rows"))
        elif change.action == "drop" and change.what == "column":
            risks.append(Risk("loss", change.name, "all values"))
        elif change.action == "add" and change.what == "column":
            add_column_risk(change, risks)
        elif change.action == "alter" and change.what == "column":
            alter_risks(change, risks)
        elif change.action == "add" and change.what == "key":
            unique_risk(comparison, change.table.name, change.key_columns, risks)
        elif change.action == "add" and change.what == "index":
            index = change.index
            if index is not None and index.unique:
                unique_risk(comparison, change.table.name, index.columns, risks)
    return risks


def add_column_risk(change: Change, risks: list[Risk]) -> None:
    column = change.column
    if column is not None and not column.null and column.default == "":
        risks.append(Risk("fail", change.name, "no value for old rows"))


def alter_risks(change: Change, risks: list[Risk]) -> None:
    before = change.before
    after = change.column
    if before is None or after is None:
        return
    if before.type != after.type and not is_safe_type_change(before.type, after.type):
        text = f"values of {before.type} may not fit into {after.type}"
        if enum_words(before.type) and enum_words(after.type):
            text = "rows may have " + ", ".join(missing_words(before.type, after.type))
        risks.append(Risk("fail", change.name, text))
    if before.null and not after.null:
        risks.append(Risk("fail", change.name, "rows may be without a value"))
    if change.new_reference and after.reference is not None:
        text = "values may be missing in " + reference_name(after.reference)
        risks.append(Risk("fail", change.name, text))


def unique_risk(comparison: Comparison, table: str, columns: list[str], risks: list[Risk]) -> None:
    """For a new key or unique index of a kept table."""
    if comparison.is_kept(table) and not comparison.was_unique(table, columns):
        risks.append(Risk("fail", table, "rows may be equal in " + ", ".join(columns)))
