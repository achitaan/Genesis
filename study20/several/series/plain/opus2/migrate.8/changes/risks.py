"""What can go wrong when the changes are made in a database in use."""
from changes.change import Change
from changes.matching import Matching, old_column_name
from jsontext import json_text
from schema.model import Schema, Table, enum_values

LOSS = "loss"  # data goes away
FAIL = "fail"  # the database may refuse the change because of its rows

# The digits before the point that the values of a whole number type can have.
INTEGER_DIGITS = {"int": 10, "bigint": 19}


class Risk:
    def __init__(self, level: str, name: str, text: str):
        self.level = level
        self.name = name
        self.text = text


def type_sizes(kind: str) -> list[int]:
    """The numbers in the parentheses of a varchar or decimal."""
    return [int(part) for part in kind[kind.index("(") + 1:-1].split(",")]


def is_safe_change(old: str, new: str) -> bool:
    """Whether every value of the old type, not both being enums, fits into the new one."""
    if new == "text" or (old, new) in [("int", "bigint"), ("date", "timestamp")]:
        return True
    if old.startswith("varchar") and new.startswith("varchar"):
        return type_sizes(new)[0] >= type_sizes(old)[0]
    if old.startswith("enum") and new.startswith("varchar"):
        return type_sizes(new)[0] >= max([len(value) for value in enum_values(old)])
    if new.startswith("decimal"):
        precision, scale = type_sizes(new)
        if old in INTEGER_DIGITS:
            return precision - scale >= INTEGER_DIGITS[old]
        if old.startswith("decimal"):
            old_precision, old_scale = type_sizes(old)
            return scale >= old_scale and precision - scale >= old_precision - old_scale
    return False


def type_risk(name: str, old: str, new: str) -> list[Risk]:
    """The risk of a changed type, if it has one."""
    if enum_values(old) and enum_values(new):
        missing = [value for value in enum_values(old) if value not in enum_values(new)]
        return [Risk(FAIL, name, "rows may have " + ", ".join(missing))] if missing else []
    if is_safe_change(old, new):
        return []
    return [Risk(FAIL, name, "values of " + old + " may not fit into " + new)]


def alter_risks(change: Change) -> list[Risk]:
    old = change.previous
    new = change.column
    risks = type_risk(change.name, old.kind, new.kind) if old.kind != new.kind else []
    if old.null and not new.null:
        risks.append(Risk(FAIL, change.name, "rows may be without a value"))
    if change.new_reference and new.ref_table != "":
        risks.append(Risk(FAIL, change.name, "values may be missing in " + new.reference()))
    return risks


def was_distinct(old: Schema, table: Table, columns: list[str], matching: Matching) -> bool:
    """Whether the old form of a kept table had no equal rows in the columns."""
    before = old.by_name[matching.tables[table.name]]
    sources = [old_column_name(matching, table, table.column(name)) for name in columns]
    if sources == before.key_columns():
        return True
    return any(index.unique and index.columns == sources for index in before.indexes)


def distinct_columns(change: Change, matching: Matching) -> list[str]:
    """The columns that an added key or index wants to differ in all old rows."""
    if change.what == "key":
        return change.table.key_columns()
    index = change.table.indexes[change.index_position]
    if index.unique and change.table.name in matching.tables:
        return index.columns
    return []


def change_risks(old: Schema, change: Change, matching: Matching) -> list[Risk]:
    if change.what == "column":
        if change.action == "drop":
            return [Risk(LOSS, change.name, "all values")]
        if change.action == "add" and change.column.needs_value():
            return [Risk(FAIL, change.name, "no value for old rows")]
        return alter_risks(change) if change.action == "alter" else []
    if change.what == "table":
        return [Risk(LOSS, change.name, "all rows")] if change.action == "drop" else []
    if change.action != "add":
        return []
    columns = distinct_columns(change, matching)
    if columns == [] or was_distinct(old, change.table, columns, matching):
        return []
    return [Risk(FAIL, change.table.name, "rows may be equal in " + ", ".join(columns))]


def find_risks(old: Schema, changes: list[Change], matching: Matching) -> list[Risk]:
    """The risks of the changes that lead from the old schema to another."""
    risks: list[Risk] = []
    for change in changes:
        risks += change_risks(old, change, matching)
    return risks


def text_risks(risks: list[Risk]) -> str:
    if len(risks) == 0:
        return "no risks\n"
    lines = [risk.level + " " + risk.name + ": " + risk.text + "\n" for risk in risks]
    return "".join(lines) + str(len(risks)) + " risks\n"


def json_risks(risks: list[Risk]) -> str:
    return json_text([
        {"level": risk.level, "name": risk.name, "text": risk.text} for risk in risks
    ])
