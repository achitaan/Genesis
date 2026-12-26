"""The changes that can lose data or fail because of the rows that exist."""

from changes.change import Change
from changes.matching import Matching
from changes.types import is_safe, missing_words
from schema.model import Column, Schema
from schema.words import enum_words


class Risk:
    def __init__(self, level: str, name: str, text: str) -> None:
        self.level = level  # loss or fail
        self.name = name
        self.text = text


def find_risks(changes: list[Change], old: Schema, matching: Matching) -> list[Risk]:
    """The risks in the order of the changes, which lead away from old."""
    risks: list[Risk] = []
    for change in changes:
        if change.action == "drop" and change.what == "table":
            risks.append(Risk("loss", change.name, "all rows"))
        elif change.action == "drop" and change.what == "column":
            risks.append(Risk("loss", change.name, "all values"))
        elif change.action == "add" and change.what == "column":
            column = change.column
            if column is not None and not column.null and column.default == "":
                risks.append(Risk("fail", change.name, "no value for old rows"))
        elif change.action == "alter" and change.what == "column":
            risks += alter_risks(change)
        elif change.action == "add" and change.what == "key":
            risks += equal_rows_risks(change.table.name, change.table.key_names(), old, matching)
        elif change.action == "add" and change.index is not None and change.index.unique:
            risks += equal_rows_risks(change.index.table, change.index.columns, old, matching)
    return risks


def alter_risks(change: Change) -> list[Risk]:
    before: Column | None = change.before
    after: Column | None = change.column
    if before is None or after is None:
        return []
    risks: list[Risk] = []
    if not is_safe(before.type, after.type):
        risks.append(Risk("fail", change.name, type_risk_text(before.type, after.type)))
    if before.null and not after.null:
        risks.append(Risk("fail", change.name, "rows may be without a value"))
    reference = after.reference
    if change.reference_changed and reference is not None:
        text = f"values may be missing in {reference.table}.{reference.column}"
        risks.append(Risk("fail", change.name, text))
    return risks


def type_risk_text(before: str, after: str) -> str:
    """For a change of type that is not safe."""
    if enum_words(before) and enum_words(after):
        return "rows may have " + ", ".join(missing_words(before, after))
    return f"values of {before} may not fit into {after}"


def equal_rows_risks(
    table: str, columns: list[str], old: Schema, matching: Matching
) -> list[Risk]:
    """For a new key or unique index; none for an added table."""
    old_table = old.find(matching.tables.get(table, ""))
    if old_table is None:
        return []
    former = [matching.columns.get(table + "." + name, "") for name in columns]
    unique_before = [old_table.key_names()]
    unique_before += [index.columns for index in old_table.indexes if index.unique]
    if any(former == [old_table.name + "." + name for name in names] for names in unique_before):
        return []
    return [Risk("fail", table, "rows may be equal in " + ", ".join(columns))]
