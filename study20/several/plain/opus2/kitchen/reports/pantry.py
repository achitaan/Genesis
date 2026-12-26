"""The contents of the pantry."""

from reports.layout import json_lines, markdown_lines

EMPTY = "The pantry is empty"


def _text(items):
    return [f"{amount} {item}" for item, amount in items] or [EMPTY]


def _markdown(items):
    return markdown_lines([["# Pantry"], [f"- {amount} {item}" for item, amount in items] or [EMPTY]])


def _json(items):
    return json_lines([{"item": item, "amount": str(amount)} for item, amount in items])


# Each takes sorted pairs of an item and an amount.
PANTRY_FORMATS = {"text": _text, "markdown": _markdown, "json": _json}
