"""Pieces shared by the reports."""

import json


def json_lines(data):
    return json.dumps(data, indent=2, ensure_ascii=False).split("\n")


def join_parts(parts):
    """Joins lists of lines with one empty line between any two."""
    lines = []
    for part in parts:
        if lines:
            lines.append("")
        lines.extend(part)
    return lines


def title_with_servings(recipe, servings):
    return f"{recipe.name} ({servings})"
