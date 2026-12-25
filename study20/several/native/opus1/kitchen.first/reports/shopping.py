"""The report of `shop`."""

from recipes.amounts import Ingredient, format_amount, format_ingredient
from recipes.book import Recipe
from reports.jsontext import json_list, json_object, json_string
from storage.aislesfile import OTHER, Aisles

NOTHING = "Nothing to buy"


class Order:
    """A recipe with the number of servings wanted."""

    def __init__(self, recipe: Recipe, servings: int) -> None:
        self.recipe = recipe
        self.servings = servings

    def describe(self) -> str:
        return f"{self.recipe.name} ({self.servings})"


class Section:
    """The entries of one aisle; the name is empty without an aisles file."""

    def __init__(self, name: str, entries: list[Ingredient]) -> None:
        self.name = name
        self.entries = entries


def make_sections(entries: list[Ingredient], aisles: Aisles | None) -> list[Section]:
    """Divides sorted entries into the aisles that have any."""
    if aisles is None:
        return [Section("", entries)] if entries else []
    sections: list[Section] = []
    for name in aisles.names + [OTHER]:
        chosen = [entry for entry in entries if aisles.find(entry.item) == name]
        if chosen:
            sections.append(Section(name, chosen))
    return sections


def shopping_report(orders: list[Order], sections: list[Section], style: str) -> str:
    if style == "json":
        return as_json(orders, sections)
    title = ", ".join([order.describe() for order in orders])
    if style == "markdown":
        return as_markdown(title, sections)
    return as_text(title, sections)


def as_text(title: str, sections: list[Section]) -> str:
    lines = ["Shopping list for " + title]
    for section in sections:
        if section.name != "":
            lines.append(section.name)
        for entry in section.entries:
            lines.append("  " + format_ingredient(entry))
    if not sections:
        lines.append(NOTHING)
    return "\n".join(lines) + "\n"


def as_markdown(title: str, sections: list[Section]) -> str:
    parts = ["# Shopping list", "For " + title]
    for section in sections:
        if section.name != "":
            parts.append("## " + section.name)
        parts.append("\n".join(["- [ ] " + format_ingredient(entry) for entry in section.entries]))
    if not sections:
        parts.append(NOTHING)
    return "\n\n".join(parts) + "\n"


def as_json(orders: list[Order], sections: list[Section]) -> str:
    recipes: list[str] = []
    for order in orders:
        recipes.append(json_object([
            ("name", json_string(order.recipe.name)),
            ("serves", str(order.servings)),
        ]))
    items: list[str] = []
    for section in sections:
        aisle = "null" if section.name == "" else json_string(section.name)
        for entry in section.entries:
            items.append(json_object([
                ("aisle", aisle),
                ("item", json_string(entry.item)),
                ("amount", json_string(format_amount(entry.amount))),
            ]))
    return json_object([("recipes", json_list(recipes)), ("items", json_list(items))]) + "\n"
