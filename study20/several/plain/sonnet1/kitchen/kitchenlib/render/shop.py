"""Shopping lists."""
from ..amounts import format_amount
from . import join_parts, to_json, to_lines


def group_by_aisle(entries, aisles):
    """[(aisle name or None, entries)] with only the groups that have any."""
    if aisles is None:
        return [(None, entries)] if entries else []
    place = {item: index for index, aisle in enumerate(aisles)
             for item in aisle.items}
    groups = [(aisle.name, []) for aisle in aisles] + [("Other", [])]
    for entry in entries:
        groups[place.get(entry[0], len(aisles))][1].append(entry)
    return [group for group in groups if group[1]]


def _amount_item(entry):
    item, kind, value = entry
    return "%s %s" % (format_amount(kind, value), item)


def render(recipes, entries, aisles, style):
    """recipes is a list of (name, servings)."""
    groups = group_by_aisle(entries, aisles)
    wanted = ", ".join("%s (%d)" % pair for pair in recipes)
    if style == "json":
        return to_json({
            "recipes": [{"name": name, "serves": servings}
                        for name, servings in recipes],
            "items": [{"aisle": aisle, "item": item,
                       "amount": format_amount(kind, value)}
                      for aisle, group in groups
                      for item, kind, value in group]})
    if style == "markdown":
        parts = [["# Shopping list"], ["For " + wanted]]
        for aisle, group in groups:
            if aisle is not None:
                parts.append(["## " + aisle])
            parts.append(["- [ ] " + _amount_item(entry) for entry in group])
        if not groups:
            parts.append(["Nothing to buy"])
        return join_parts(parts)
    lines = ["Shopping list for " + wanted]
    for aisle, group in groups:
        if aisle is not None:
            lines.append(aisle)
        lines += ["  " + _amount_item(entry) for entry in group]
    if not groups:
        lines.append("Nothing to buy")
    return to_lines(lines)
