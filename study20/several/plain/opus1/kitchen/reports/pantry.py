"""The contents of the pantry."""

from amounts import format_amount, format_entry
from reports.layout import json_lines

EMPTY = "The pantry is empty"


def pantry_lines(stock, form):
    entries = stock.entries()
    if form == "json":
        return json_lines([
            {"item": entry.item, "amount": format_amount(value, entry.kind)}
            for entry, value in entries
        ])
    if not entries:
        return [EMPTY]
    lines = [format_entry(entry, value) for entry, value in entries]
    if form == "markdown":
        return ["# Pantry", "", *(f"- {line}" for line in lines)]
    return lines
