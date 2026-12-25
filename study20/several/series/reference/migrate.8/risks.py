"""What can go wrong when changes are made to tables with rows in them."""

import json
from dataclasses import dataclass

from changes import ADD, ALTER, DROP

LOSS, FAIL = "loss", "fail"
DIGITS = {"int": 10, "bigint": 19}      # digits that a decimal needs before the point


@dataclass
class Risk:
    level: str
    name: str
    text: str


def _safe(old, new):
    """Whether every value of the old type is one of the new type."""
    pair = old.name, new.name
    if old == new or new.name == "text" or pair in (("int", "bigint"), ("date", "timestamp")):
        return True
    if pair == ("enum", "varchar"):
        return max(len(word) for word in old.words) <= new.sizes[0]
    if pair == ("varchar", "varchar"):
        return new.sizes[0] >= old.sizes[0]
    if new.name == "decimal":
        size, scale = new.sizes
        if old.name in DIGITS:
            return size - scale >= DIGITS[old.name]
        if old.name == "decimal":
            return scale >= old.sizes[1] and size - scale >= old.sizes[0] - old.sizes[1]
    return False


def _of_alteration(change):
    old, new = change.old, change.item
    if old.type.words and new.type.words:
        missing = [word for word in old.type.words if word not in new.type.words]
        if missing:
            yield Risk(FAIL, change.name, f"rows may have {', '.join(missing)}")
    elif not _safe(old.type, new.type):
        yield Risk(FAIL, change.name, f"values of {old.type} may not fit into {new.type}")
    if old.null and not new.null:
        yield Risk(FAIL, change.name, "rows may be without a value")
    if new.reference and new.reference != old.reference:
        yield Risk(FAIL, change.name, f"values may be missing in {'.'.join(new.reference)}")


def _of_change(change):
    place = change.what, change.action
    if place == ("table", DROP):
        yield Risk(LOSS, change.name, "all rows")
    elif place == ("column", DROP):
        yield Risk(LOSS, change.name, "all values")
    elif place == ("column", ADD) and not change.item.null and not change.item.default:
        yield Risk(FAIL, change.name, "no value for old rows")
    elif place == ("column", ALTER):
        yield from _of_alteration(change)
    elif change.unlike:
        columns = change.item if change.what == "key" else change.item.columns
        yield Risk(FAIL, change.table.name, f"rows may be equal in {', '.join(columns)}")


def risks(changes):
    return [risk for change in changes for risk in _of_change(change)]


def text(found):
    lines = [f"{risk.level} {risk.name}: {risk.text}" for risk in found]
    return lines + [f"{len(found)} risks"] if found else ["no risks"]


def json_list(found):
    data = [{"level": risk.level, "name": risk.name, "text": risk.text} for risk in found]
    return json.dumps(data, indent=2).split("\n")


FORMATS = {"text": text, "json": json_list}
