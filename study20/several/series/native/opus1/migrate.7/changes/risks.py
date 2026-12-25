"""Finds what can go wrong when changes are made to a database with rows in it."""

import json

from changes.kinds import (
    AddColumn,
    AddIndex,
    AddKey,
    AlterColumn,
    Change,
    DropColumn,
    DropTable,
)
from schema.words import decimal_size, varchar_length

LOSS = "loss"  # data goes away
FAIL = "fail"  # the database may refuse the change

# The digits before the point that whole numbers need as a decimal.
INT_DIGITS = 10
BIGINT_DIGITS = 19


class Risk:
    def __init__(self, level: str, name: str, text: str) -> None:
        self.level = level
        self.name = name
        self.text = text


def _is_safe_type_change(old: str, new: str) -> bool:
    """Whether every value of the old type fits into the new one."""
    if new == "text":
        return True
    if new == "bigint":
        return old == "int"
    if new == "timestamp":
        return old == "date"
    if new.startswith("varchar"):
        return old.startswith("varchar") and varchar_length(new) >= varchar_length(old)
    if new.startswith("decimal"):
        digits, scale = decimal_size(new)
        if old == "int":
            return digits - scale >= INT_DIGITS
        if old == "bigint":
            return digits - scale >= BIGINT_DIGITS
        if old.startswith("decimal"):
            old_digits, old_scale = decimal_size(old)
            return scale >= old_scale and digits - scale >= old_digits - old_scale
    return False


def _alter_risks(change: AlterColumn) -> list[Risk]:
    old = change.old
    new = change.new
    texts: list[str] = []
    if old.type != new.type and not _is_safe_type_change(old.type, new.type):
        texts.append(f"values of {old.type} may not fit into {new.type}")
    if old.is_null and not new.is_null:
        texts.append("rows may be without a value")
    if change.is_reference_changed() and new.reference_table:
        texts.append(f"values may be missing in {new.reference()}")
    return [Risk(FAIL, change.name, text) for text in texts]


def _equal_rows(table_name: str, columns: list[str]) -> Risk:
    return Risk(FAIL, table_name, f"rows may be equal in {', '.join(columns)}")


def _risks_of(change: Change) -> list[Risk]:
    if isinstance(change, DropTable):
        return [Risk(LOSS, change.name, "all rows")]
    if isinstance(change, DropColumn):
        return [Risk(LOSS, change.name, "all values")]
    if isinstance(change, AddColumn):
        if change.needs_value():
            return [Risk(FAIL, change.name, "no value for old rows")]
    if isinstance(change, AlterColumn):
        return _alter_risks(change)
    if isinstance(change, AddKey):
        if change.may_meet_equal_rows:
            return [_equal_rows(change.name, change.table.key_columns())]
    if isinstance(change, AddIndex):
        if change.may_meet_equal_rows:
            return [_equal_rows(change.index.table, change.index.columns)]
    return []


def find_risks(changes: list[Change]) -> list[Risk]:
    """The risks in the order of the changes."""
    risks: list[Risk] = []
    for change in changes:
        risks.extend(_risks_of(change))
    return risks


def risks_as_text(risks: list[Risk]) -> list[str]:
    if not risks:
        return ["no risks"]
    lines = [f"{risk.level} {risk.name}: {risk.text}" for risk in risks]
    lines.append(f"{len(risks)} risks")
    return lines


def risks_as_json(risks: list[Risk]) -> list[str]:
    items = [{"level": risk.level, "name": risk.name, "text": risk.text} for risk in risks]
    return [json.dumps(items, indent=2, ensure_ascii=False)]
