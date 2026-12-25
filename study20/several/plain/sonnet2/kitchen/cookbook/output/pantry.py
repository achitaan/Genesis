"""What is in the pantry; entries is a mapping entry -> quantity."""
from ..amounts import format_amount, format_entry
from . import as_json, lines

_EMPTY = "The pantry is empty"


def text(entries):
    return lines([format_entry(*pair) for pair in sorted(entries.items())] or [_EMPTY])


def markdown(entries):
    listed = [f"- {format_entry(*pair)}" for pair in sorted(entries.items())]
    return lines(["# Pantry", "", *(listed or [_EMPTY])])


def json_list(entries):
    return as_json([{"item": item, "amount": format_amount(kind, quantity)}
                    for (item, kind), quantity in sorted(entries.items())])


FORMATS = {"text": text, "markdown": markdown, "json": json_list}
