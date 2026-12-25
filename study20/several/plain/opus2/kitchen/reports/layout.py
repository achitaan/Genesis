"""Pieces that several reports share."""

import json


def json_lines(value):
    return json.dumps(value, indent=2, ensure_ascii=False).split("\n")


def markdown_lines(parts):
    """The lines of the parts, which are lists of lines, with an empty line between them."""
    lines = []
    for part in parts:
        if lines:
            lines.append("")
        lines += part
    return lines
