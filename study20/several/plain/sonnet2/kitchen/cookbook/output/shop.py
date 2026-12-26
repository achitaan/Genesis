"""Shopping lists.

Each form gets the wanted (recipe, servings) pairs, the entries to buy as
mapping entry -> quantity, and the aisles (None without an aisles file).
"""
from ..amounts import format_amount, format_entry
from ..files.aisles import OTHER
from . import as_json, lines, parts


def _grouped(entries, aisles):
    """(aisle, [(entry, quantity)]) in the order of the list; aisle may be None."""
    ordered = sorted(entries.items())
    if aisles is None:
        return [(None, ordered)] if ordered else []
    aisle_of = {item: aisle.name for aisle in aisles for item in aisle.items}
    groups = {name: [] for name in [*(aisle.name for aisle in aisles), OTHER]}
    for entry, quantity in ordered:
        groups[aisle_of.get(entry[0], OTHER)].append((entry, quantity))
    return [(name, group) for name, group in groups.items() if group]


def _for_whom(wanted):
    return ", ".join(f"{recipe.name} ({servings})" for recipe, servings in wanted)


def text(wanted, entries, aisles):
    out = [f"Shopping list for {_for_whom(wanted)}"]
    for name, group in _grouped(entries, aisles):
        if name is not None:
            out.append(name)
        out += [f"  {format_entry(*pair)}" for pair in group]
    if not entries:
        out.append("Nothing to buy")
    return lines(out)


def markdown(wanted, entries, aisles):
    blocks = [["# Shopping list"], [f"For {_for_whom(wanted)}"]]
    for name, group in _grouped(entries, aisles):
        if name is not None:
            blocks.append([f"## {name}"])
        blocks.append([f"- [ ] {format_entry(*pair)}" for pair in group])
    if not entries:
        blocks.append(["Nothing to buy"])
    return parts(blocks)


def json_object(wanted, entries, aisles):
    return as_json({
        "recipes": [{"name": recipe.name, "serves": servings}
                    for recipe, servings in wanted],
        "items": [
            {"aisle": name, "item": item, "amount": format_amount(kind, quantity)}
            for name, group in _grouped(entries, aisles)
            for (item, kind), quantity in group
        ],
    })


FORMATS = {"text": text, "markdown": markdown, "json": json_object}
