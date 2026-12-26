"""The three forms of a shopping list."""
from fractions import Fraction

from data.aisles import Aisle
from data.amounts import format_amount
from data.entries import item_of, kind_of
from render.json_text import block, string


class Chosen:
    """A recipe asked for, under its name in the book."""

    def __init__(self, name: str, servings: int):
        self.name = name
        self.servings = servings


class Group:
    """The entries of one aisle; `named` is False without an aisles file."""

    def __init__(self, name: str, named: bool):
        self.name = name
        self.named = named
        self.keys: list[str] = []


def group_entries(keys: list[str], aisles: list[Aisle], with_aisles: bool) -> list[Group]:
    """The groups that have entries, in the order in which they are printed."""
    if not with_aisles:
        single = Group("", False)
        single.keys = keys
        return [single] if len(keys) > 0 else []
    groups: list[Group] = []
    placed: set[str] = set()
    for aisle in aisles:
        group = Group(aisle.name, True)
        wanted = set(aisle.items)
        for key in keys:
            if item_of(key) in wanted:
                group.keys.append(key)
                placed.add(key)
        if len(group.keys) > 0:
            groups.append(group)
    other = Group("Other", True)
    other.keys = [key for key in keys if key not in placed]
    if len(other.keys) > 0:
        groups.append(other)
    return groups


def amount_of(needed: dict[str, Fraction], key: str) -> str:
    return format_amount(needed[key], kind_of(key))


def title(chosen: list[Chosen]) -> str:
    return ", ".join([one.name + " (" + str(one.servings) + ")" for one in chosen])


def shop_text(chosen: list[Chosen], groups: list[Group],
              needed: dict[str, Fraction]) -> str:
    lines = ["Shopping list for " + title(chosen)]
    for group in groups:
        if group.named:
            lines.append(group.name)
        for key in group.keys:
            lines.append("  " + amount_of(needed, key) + " " + item_of(key))
    if len(groups) == 0:
        lines.append("Nothing to buy")
    return "".join([line + "\n" for line in lines])


def shop_markdown(chosen: list[Chosen], groups: list[Group],
                  needed: dict[str, Fraction]) -> str:
    parts = ["# Shopping list", "For " + title(chosen)]
    for group in groups:
        if group.named:
            parts.append("## " + group.name)
        lines = ["- [ ] " + amount_of(needed, key) + " " + item_of(key)
                 for key in group.keys]
        parts.append("\n".join(lines))
    if len(groups) == 0:
        parts.append("Nothing to buy")
    return "\n\n".join(parts) + "\n"


def shop_json(chosen: list[Chosen], groups: list[Group],
              needed: dict[str, Fraction]) -> str:
    recipes: list[str] = []
    for one in chosen:
        members = ['"name": ' + string(one.name), '"serves": ' + str(one.servings)]
        recipes.append(block("{", "}", members, "    "))
    items: list[str] = []
    for group in groups:
        aisle = string(group.name) if group.named else "null"
        for key in group.keys:
            members = ['"aisle": ' + aisle,
                       '"item": ' + string(item_of(key)),
                       '"amount": ' + string(amount_of(needed, key))]
            items.append(block("{", "}", members, "    "))
    top = ['"recipes": ' + block("[", "]", recipes, "  "),
           '"items": ' + block("[", "]", items, "  ")]
    return block("{", "}", top, "") + "\n"
