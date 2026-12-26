"""The three forms of `pantry`."""
from fractions import Fraction

from data.amounts import format_amount
from data.entries import item_of, kind_of
from render.json_text import block, string


def pantry_keys(stock: dict[str, Fraction]) -> list[str]:
    return [key for key in sorted(stock.keys()) if stock[key] > 0]


def pantry_lines(stock: dict[str, Fraction]) -> list[str]:
    return [format_amount(stock[key], kind_of(key)) + " " + item_of(key)
            for key in pantry_keys(stock)]


def pantry_text(stock: dict[str, Fraction]) -> str:
    lines = pantry_lines(stock)
    if len(lines) == 0:
        return "The pantry is empty\n"
    return "".join([line + "\n" for line in lines])


def pantry_markdown(stock: dict[str, Fraction]) -> str:
    lines = pantry_lines(stock)
    if len(lines) == 0:
        return "# Pantry\n\nThe pantry is empty\n"
    return "# Pantry\n\n" + "".join(["- " + line + "\n" for line in lines])


def pantry_json(stock: dict[str, Fraction]) -> str:
    items: list[str] = []
    for key in pantry_keys(stock):
        amount = format_amount(stock[key], kind_of(key))
        members = ['"item": ' + string(item_of(key)), '"amount": ' + string(amount)]
        items.append(block("{", "}", members, "  "))
    return block("[", "]", items, "") + "\n"
