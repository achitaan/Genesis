"""The shopping list."""

from amounts import format_amount, format_entry
from files.aisles import OTHER
from reports.layout import join_parts, json_lines, title_with_servings

NOTHING = "Nothing to buy"


def shopping_lines(orders, stock, aisles, form):
    """The list for orders (pairs of recipe and servings).

    stock is what has to be bought; aisles is None if they do not matter.
    """
    return _FORMS[form](orders, _groups(stock, aisles))


def _groups(stock, aisles):
    """Pairs of aisle and its entries, leaving out empty aisles."""
    entries = stock.entries()
    if aisles is None:
        return [(None, entries)] if entries else []
    groups = {name: [] for name in [*aisles.names, OTHER]}
    for entry, value in entries:
        groups[aisles.aisle_of(entry.item)].append((entry, value))
    return [(name, members) for name, members in groups.items() if members]


def _titles(orders):
    return ", ".join(title_with_servings(recipe, servings) for recipe, servings in orders)


def _text(orders, groups):
    lines = [f"Shopping list for {_titles(orders)}"]
    for aisle, entries in groups:
        if aisle is not None:
            lines.append(aisle)
        lines += [f"  {format_entry(entry, value)}" for entry, value in entries]
    return lines if groups else [*lines, NOTHING]


def _markdown(orders, groups):
    parts = [["# Shopping list"], [f"For {_titles(orders)}"]]
    for aisle, entries in groups:
        if aisle is not None:
            parts.append([f"## {aisle}"])
        parts.append([f"- [ ] {format_entry(entry, value)}" for entry, value in entries])
    return join_parts(parts if groups else [*parts, [NOTHING]])


def _json(orders, groups):
    return json_lines({
        "recipes": [
            {"name": recipe.name, "serves": servings} for recipe, servings in orders
        ],
        "items": [
            {
                "aisle": aisle,
                "item": entry.item,
                "amount": format_amount(value, entry.kind),
            }
            for aisle, entries in groups
            for entry, value in entries
        ],
    })


_FORMS = {"text": _text, "markdown": _markdown, "json": _json}
