"""What differs between a column and the one that it was."""

from changes.matching import Matching
from schema.model import Column, Reference


def same_definition(before: Column, after: Column) -> bool:
    """Whether type, null and default are the same."""
    return (before.type == after.type and before.null == after.null
            and before.default == after.default)


def same_reference(before: Column, after: Column, matching: Matching) -> bool:
    """Whether both refer to nothing or to the same or renamed column."""
    old = before.reference
    new = after.reference
    if old is None or new is None:
        return old is None and new is None
    target = matching.columns.get(new.table + "." + new.column, "")
    return target == old.table + "." + old.column


def present_name(reference: Reference | None, matching: Matching) -> str:
    """An old reference with the new names of what is kept, or `none`."""
    if reference is None:
        return "none"
    way_forth = matching.reversed()
    table = way_forth.tables.get(reference.table, reference.table)
    full_name = way_forth.columns.get(reference.table + "." + reference.column, "")
    column = reference.column if full_name == "" else full_name.split(".")[1]
    return table + "." + column


def reference_name(reference: Reference | None) -> str:
    if reference is None:
        return "none"
    return reference.table + "." + reference.column


def describe_note(before: str, after: str) -> str:
    """Another note of a column or a table; an empty one is `none`."""
    return f"note {before or 'none'} -> {after or 'none'}"


def describe_differences(before: Column, after: Column, matching: Matching) -> str:
    """What an alter changes, or an empty text if nothing differs."""
    parts: list[str] = []
    if before.type != after.type:
        parts.append(f"type {before.type} -> {after.type}")
    if before.null != after.null:
        parts.append("null -> not null" if before.null else "not null -> null")
    if before.default != after.default:
        parts.append(f"default {before.default or 'none'} -> {after.default or 'none'}")
    if not same_reference(before, after, matching):
        old_target = present_name(before.reference, matching)
        parts.append(f"reference {old_target} -> {reference_name(after.reference)}")
    if before.note != after.note:
        parts.append(describe_note(before.note, after.note))
    return "; ".join(parts)
