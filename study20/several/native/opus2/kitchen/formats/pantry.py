"""The formats of `pantry`."""

from amounts import Stock, show_amount, show_entry
from formats.jsontext import json_list, json_object, json_text

EMPTY = "The pantry is empty"


def _as_json(stock: Stock) -> str:
    items: list[str] = []
    for entry in sorted(stock):
        amount = json_text(show_amount(stock[entry], entry[1]))
        items.append(json_object([("item", json_text(entry[0])), ("amount", amount)]))
    return json_list(items)


def format_pantry(stock: Stock, form: str) -> list[str]:
    if form == "json":
        return [_as_json(stock)]
    entries = [show_entry(entry, stock[entry]) for entry in sorted(stock)]
    if form == "markdown":
        return ["# Pantry", ""] + ([f"- {text}" for text in entries] or [EMPTY])
    return entries or [EMPTY]
