"""What differs between a kept column and its former self, and between keys."""

from changes.matching import Matching
from schema.model import Column, Reference, Table


def same_reference(matching: Matching, before: Column, after: Column) -> bool:
    """Renamed tables and columns are the same."""
    old = before.reference
    new = after.reference
    if old is None or new is None:
        return old is None and new is None
    target = matching.columns.get(new.table + "." + new.column, "")
    return target == old.table + "." + old.column


def old_reference_name(matching: Matching, reference: Reference | None) -> str:
    """A reference of the old schema, with new names for what is kept."""
    if reference is None:
        return "none"
    back = matching.reversed()
    table = back.tables.get(reference.table, reference.table)
    full_name = back.columns.get(reference.table + "." + reference.column, "")
    column = full_name.split(".")[1] if full_name else reference.column
    return table + "." + column


def reference_name(reference: Reference | None) -> str:
    return "none" if reference is None else reference.table + "." + reference.column


def describe_note(before: str, after: str) -> str:
    return f"note {before or 'none'} -> {after or 'none'}"


def describe_differences(matching: Matching, before: Column, after: Column) -> str:
    """What an alter changes, or an empty text if nothing differs."""
    parts: list[str] = []
    if before.type != after.type:
        parts.append(f"type {before.type} -> {after.type}")
    if before.null != after.null:
        parts.append("null -> not null" if before.null else "not null -> null")
    if before.default != after.default:
        parts.append(f"default {before.default or 'none'} -> {after.default or 'none'}")
    if not same_reference(matching, before, after):
        old = old_reference_name(matching, before.reference)
        parts.append(f"reference {old} -> {reference_name(after.reference)}")
    if before.note != after.note:
        parts.append(describe_note(before.note, after.note))
    return "; ".join(parts)


def same_key(matching: Matching, old: Table, new: Table) -> bool:
    """Whether the key is made of the same or renamed columns in the same order."""
    before = [old.name + "." + name for name in old.key_names()]
    after = [matching.columns.get(new.name + "." + name, "") for name in new.key_names()]
    return before == after


def old_key_names(matching: Matching, old: Table) -> list[str]:
    """The columns of an old key, with new names for those that are kept."""
    back = matching.reversed()
    return [
        back.columns.get(old.name + "." + name, old.name + "." + name).split(".")[1]
        for name in old.key_names()
    ]
