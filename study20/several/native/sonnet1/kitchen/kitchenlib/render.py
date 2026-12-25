"""Turning results into text, markdown and JSON."""
import json
from fractions import Fraction

from kitchenlib import amounts


def as_json(value):
    return [json.dumps(value, indent=2, ensure_ascii=False)]


def ingredient_lines(recipe, factor):
    lines = []
    for what, index in recipe.order:
        if what == "use":
            use = recipe.uses[index]
            amount = amounts.format_amount(use.amount.value * factor, use.amount.kind)
            lines.append(amount + " " + use.item.lower())
        else:
            part = recipe.withs[index]
            number = amounts.format_number(part.servings * factor)
            lines.append(number + " servings of " + part.name)
    return lines


def numbered(steps):
    return [str(index + 1) + ". " + steps[index] for index in range(len(steps))]


def join_parts(parts):
    """Markdown parts, one empty line between any two."""
    lines = []
    for part in parts:
        if len(lines) > 0:
            lines.append("")
        lines.extend(part)
    return lines


def show_text(recipe, servings, ingredients):
    lines = [recipe.name + " (serves " + str(servings) + ")"]
    if len(recipe.tags) > 0:
        lines.append("tags: " + ", ".join(recipe.tags))
    lines.append("")
    lines.append("Ingredients")
    lines.extend(["- " + line for line in ingredients])
    if len(recipe.steps) > 0:
        lines.append("")
        lines.append("Steps")
        lines.extend(numbered(recipe.steps))
    return lines


def show_markdown(recipe, servings, ingredients):
    parts = [
        ["# " + recipe.name],
        ["Serves " + str(servings)],
        ["## Ingredients"],
        ["- " + line for line in ingredients],
    ]
    if len(recipe.steps) > 0:
        parts.append(["## Steps"])
        parts.append(numbered(recipe.steps))
    if len(recipe.tags) > 0:
        parts.append(["Tags: " + " ".join(["`" + tag + "`" for tag in recipe.tags])])
    return join_parts(parts)


def show(recipe, servings, style):
    factor = Fraction(servings, recipe.serves)
    ingredients = ingredient_lines(recipe, factor)
    if style == "json":
        return as_json({
            "name": recipe.name,
            "serves": servings,
            "tags": recipe.tags,
            "ingredients": ingredients,
            "steps": recipe.steps,
        })
    if style == "markdown":
        return show_markdown(recipe, servings, ingredients)
    return show_text(recipe, servings, ingredients)


class Group:
    """The entries of one aisle; `aisle` is None without aisles."""

    def __init__(self, aisle):
        self.aisle = aisle
        self.keys = []


def group_entries(keys, aisles):
    """Sorted keys split by aisle, in the order of the aisles file."""
    if aisles is None:
        groups = [Group(None)]
        groups[0].keys = keys
    else:
        groups = [Group(name) for name in aisles.names]
        groups.append(Group("Other"))
        positions = {}
        for index in range(len(aisles.names)):
            positions[aisles.names[index]] = index
        for key in keys:
            item = key[0]
            if item in aisles.of_item:
                groups[positions[aisles.of_item[item]]].keys.append(key)
            else:
                groups[-1].keys.append(key)
    return [group for group in groups if len(group.keys) > 0]


def chosen_title(chosen):
    return ", ".join([recipe.name + " (" + str(servings) + ")" for recipe, servings in chosen])


def shop_text(chosen, groups, needed):
    lines = ["Shopping list for " + chosen_title(chosen)]
    for group in groups:
        if group.aisle is not None:
            lines.append(group.aisle)
        for key in group.keys:
            lines.append("  " + amounts.format_entry(key, needed[key]))
    if len(groups) == 0:
        lines.append("Nothing to buy")
    return lines


def shop_markdown(chosen, groups, needed):
    parts = [["# Shopping list"], ["For " + chosen_title(chosen)]]
    for group in groups:
        if group.aisle is not None:
            parts.append(["## " + group.aisle])
        parts.append(["- [ ] " + amounts.format_entry(key, needed[key]) for key in group.keys])
    if len(groups) == 0:
        parts.append(["Nothing to buy"])
    return join_parts(parts)


def shop_json(chosen, groups, needed):
    recipes = [{"name": recipe.name, "serves": servings} for recipe, servings in chosen]
    items = []
    for group in groups:
        for item, kind in group.keys:
            amount = amounts.format_amount(needed[(item, kind)], kind)
            items.append({"aisle": group.aisle, "item": item, "amount": amount})
    return as_json({"recipes": recipes, "items": items})


def pantry_lines(stock, style):
    keys = sorted([key for key in stock if stock[key] > 0])
    if style == "json":
        entries = []
        for item, kind in keys:
            entries.append({"item": item, "amount": amounts.format_amount(stock[(item, kind)], kind)})
        return as_json(entries)
    entries_text = [amounts.format_entry(key, stock[key]) for key in keys]
    if style == "markdown":
        if len(keys) == 0:
            return ["# Pantry", "", "The pantry is empty"]
        return ["# Pantry", ""] + ["- " + line for line in entries_text]
    if len(keys) == 0:
        return ["The pantry is empty"]
    return entries_text
