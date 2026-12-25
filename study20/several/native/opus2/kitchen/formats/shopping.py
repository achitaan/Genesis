"""The formats of `shop`."""

from amounts import Entry, Stock, show_amount, show_entry
from files.aisles import Aisles
from formats.jsontext import json_list, json_object, json_text
from recipes import Portion

NOTHING = "Nothing to buy"


class Group:
    """Entries that stand together; `aisle` is None without an aisles file."""

    def __init__(self, aisle: str | None, entries: list[Entry]) -> None:
        self.aisle = aisle
        self.entries = entries


def _group_entries(needed: Stock, aisles: Aisles | None) -> list[Group]:
    """The groups that have entries, in the order of the list."""
    entries = sorted(needed)
    if aisles is None:
        return [Group(None, entries)] if entries else []
    groups: list[Group] = []
    for aisle in aisles.all_names():
        found = [entry for entry in entries if aisles.find(entry[0]) == aisle]
        if found:
            groups.append(Group(aisle, found))
    return groups


def _portion_names(portions: list[Portion]) -> str:
    return ", ".join([f"{portion.recipe.name} ({portion.servings})" for portion in portions])


def _as_text(portions: list[Portion], needed: Stock, groups: list[Group]) -> list[str]:
    lines = [f"Shopping list for {_portion_names(portions)}"]
    for group in groups:
        if group.aisle is not None:
            lines.append(group.aisle)
        for entry in group.entries:
            lines.append(f"  {show_entry(entry, needed[entry])}")
    if not groups:
        lines.append(NOTHING)
    return lines


def _as_markdown(portions: list[Portion], needed: Stock, groups: list[Group]) -> list[str]:
    lines = ["# Shopping list", "", f"For {_portion_names(portions)}"]
    for group in groups:
        if group.aisle is not None:
            lines.extend(["", f"## {group.aisle}"])
        lines.append("")
        for entry in group.entries:
            lines.append(f"- [ ] {show_entry(entry, needed[entry])}")
    if not groups:
        lines.extend(["", NOTHING])
    return lines


def _as_json(portions: list[Portion], needed: Stock, groups: list[Group]) -> str:
    recipes: list[str] = []
    for portion in portions:
        name = json_text(portion.recipe.name)
        recipes.append(json_object([("name", name), ("serves", str(portion.servings))]))
    items: list[str] = []
    for group in groups:
        aisle = "null" if group.aisle is None else json_text(group.aisle)
        for entry in group.entries:
            amount = json_text(show_amount(needed[entry], entry[1]))
            items.append(
                json_object([("aisle", aisle), ("item", json_text(entry[0])), ("amount", amount)])
            )
    return json_object([("recipes", json_list(recipes)), ("items", json_list(items))])


def format_shopping_list(
    portions: list[Portion], needed: Stock, aisles: Aisles | None, form: str
) -> list[str]:
    groups = _group_entries(needed, aisles)
    if form == "json":
        return [_as_json(portions, needed, groups)]
    if form == "markdown":
        return _as_markdown(portions, needed, groups)
    return _as_text(portions, needed, groups)
