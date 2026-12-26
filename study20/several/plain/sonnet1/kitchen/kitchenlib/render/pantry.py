"""The contents of the pantry."""
from ..amounts import format_amount, format_entry
from . import join_parts, to_json, to_lines


def render(entries, style):
    if style == "json":
        return to_json([{"item": item, "amount": format_amount(kind, value)}
                        for item, kind, value in entries])
    lines = [format_entry(*entry) for entry in entries]
    if style == "markdown":
        body = ["- " + line for line in lines] or ["The pantry is empty"]
        return join_parts([["# Pantry"], body])
    return to_lines(lines or ["The pantry is empty"])
