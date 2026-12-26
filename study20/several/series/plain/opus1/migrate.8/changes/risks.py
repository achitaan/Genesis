"""Finds which changes can lose data or fail on a database that is in use."""

import json
from dataclasses import dataclass

from changes.kinds import (
    AddColumn,
    AddIndex,
    AddKey,
    AlterColumn,
    Change,
    DropColumn,
    DropTable,
)
from schema.words import enum_words, type_numbers

LOSS = "loss"
FAIL = "fail"

# The digits before the point that a decimal needs for all values of a type.
DIGITS_OF_WHOLE = {"int": 10, "bigint": 19}


@dataclass
class Risk:
    level: str
    name: str
    text: str


def _is_safe_type_change(old: str, new: str) -> bool:
    """Whether all values of the old type fit into the new one."""
    if new == "text" or (old, new) in (("int", "bigint"), ("date", "timestamp")):
        return True
    old_words = enum_words(old)
    if old_words and new.startswith("varchar"):
        return max([len(word) for word in old_words]) <= type_numbers(new)[0]
    if old_words or enum_words(new):
        return False
    old_numbers = type_numbers(old)
    new_numbers = type_numbers(new)
    if old.startswith("varchar") and new.startswith("varchar"):
        return new_numbers[0] >= old_numbers[0]
    if not new.startswith("decimal"):
        return False
    digits, scale = new_numbers
    if old in DIGITS_OF_WHOLE:
        return digits - scale >= DIGITS_OF_WHOLE[old]
    if old.startswith("decimal"):
        old_digits, old_scale = old_numbers
        return scale >= old_scale and digits - scale >= old_digits - old_scale
    return False


def _type_risk(old: str, new: str) -> str:
    """What may go wrong with the values of the old type; empty if nothing."""
    old_words = enum_words(old)
    new_words = enum_words(new)
    if old_words and new_words:
        missing = [word for word in old_words if word not in new_words]
        return f"rows may have {', '.join(missing)}" if missing else ""
    if _is_safe_type_change(old, new):
        return ""
    return f"values of {old} may not fit into {new}"


def _alter_risks(change: AlterColumn) -> list[Risk]:
    old = change.old
    new = change.new
    texts: list[str] = []
    type_risk = _type_risk(old.type, new.type) if old.type != new.type else ""
    if type_risk:
        texts.append(type_risk)
    if old.is_null and not new.is_null:
        texts.append("rows may be without a value")
    if new.reference() and old.reference() != new.reference():
        texts.append(f"values may be missing in {new.reference()}")
    return [Risk(FAIL, change.name, text) for text in texts]


def _equal_rows(table_name: str, columns: list[str]) -> Risk:
    return Risk(FAIL, table_name, f"rows may be equal in {', '.join(columns)}")


def _risks_of(change: Change) -> list[Risk]:
    if isinstance(change, DropTable):
        return [Risk(LOSS, change.name, "all rows")]
    if isinstance(change, DropColumn):
        return [Risk(LOSS, change.name, "all values")]
    if isinstance(change, AddColumn) and change.needs_value():
        return [Risk(FAIL, change.name, "no value for old rows")]
    if isinstance(change, AlterColumn):
        return _alter_risks(change)
    if isinstance(change, AddKey) and change.is_new_rule:
        return [_equal_rows(change.table.name, change.table.key())]
    if isinstance(change, AddIndex) and change.is_new_rule:
        return [_equal_rows(change.index.table, change.index.columns)]
    return []


def find_risks(changes: list[Change]) -> list[Risk]:
    """The risks in the order of the changes."""
    return [risk for change in changes for risk in _risks_of(change)]


def risks_as_text(risks: list[Risk]) -> list[str]:
    if not risks:
        return ["no risks"]
    lines = [f"{risk.level} {risk.name}: {risk.text}" for risk in risks]
    return lines + [f"{len(risks)} risks"]


def risks_as_json(risks: list[Risk]) -> list[str]:
    items = [{"level": risk.level, "name": risk.name, "text": risk.text} for risk in risks]
    return [json.dumps(items, indent=2, ensure_ascii=False)]
