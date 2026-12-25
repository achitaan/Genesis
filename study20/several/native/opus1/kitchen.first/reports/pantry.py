"""The report of `pantry`."""

from recipes.amounts import Ingredient, format_amount, format_ingredient
from reports.jsontext import json_list, json_object, json_string

EMPTY = "The pantry is empty"


def pantry_report(entries: list[Ingredient], style: str) -> str:
    if style == "json":
        elements: list[str] = []
        for entry in entries:
            elements.append(json_object([
                ("item", json_string(entry.item)),
                ("amount", json_string(format_amount(entry.amount))),
            ]))
        return json_list(elements) + "\n"
    lines = [format_ingredient(entry) for entry in entries]
    if style == "markdown":
        body = "\n".join(["- " + line for line in lines]) if lines else EMPTY
        return "# Pantry\n\n" + body + "\n"
    if not lines:
        return EMPTY + "\n"
    return "\n".join(lines) + "\n"
