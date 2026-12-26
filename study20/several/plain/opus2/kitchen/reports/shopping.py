"""Shopping lists."""

from files.aislesfile import OTHER
from reports.layout import json_lines, markdown_lines

NOTHING = "Nothing to buy"


def _text(orders, items, aisles):
    lines = [f"Shopping list for {_order_names(orders)}"]
    for aisle, entries in _groups(items, aisles):
        if aisle is not None:
            lines.append(aisle)
        lines += [f"  {amount} {item}" for item, amount in entries]
    return lines if items else lines + [NOTHING]


def _markdown(orders, items, aisles):
    parts = [["# Shopping list"], [f"For {_order_names(orders)}"]]
    for aisle, entries in _groups(items, aisles):
        if aisle is not None:
            parts.append([f"## {aisle}"])
        parts.append([f"- [ ] {amount} {item}" for item, amount in entries])
    return markdown_lines(parts if items else parts + [[NOTHING]])


def _json(orders, items, aisles):
    return json_lines(
        {
            "recipes": [{"name": order.recipe.name, "serves": order.servings} for order in orders],
            "items": [
                {"aisle": aisle, "item": item, "amount": str(amount)}
                for aisle, entries in _groups(items, aisles)
                for item, amount in entries
            ],
        }
    )


# Each takes the orders, sorted pairs of an item and an amount, and the Aisles or None.
SHOPPING_FORMATS = {"text": _text, "markdown": _markdown, "json": _json}


def _order_names(orders):
    return ", ".join(f"{order.recipe.name} ({order.servings})" for order in orders)


def _groups(items, aisles):
    """Pairs of an aisle and its items; without aisles one group with None, if any."""
    if aisles is None:
        return [(None, items)] if items else []
    groups = {name: [] for name in [*aisles.names, OTHER]}
    for item, amount in items:
        groups[aisles.aisle_of(item)].append((item, amount))
    return [(name, entries) for name, entries in groups.items() if entries]
