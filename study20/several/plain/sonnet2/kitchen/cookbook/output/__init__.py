"""The text, markdown and json forms of show, shop and pantry."""
import json


def lines(items):
    return "".join(item + "\n" for item in items)


def parts(blocks):
    """Markdown: blocks of lines with one empty line between them."""
    return "\n".join(lines(block) for block in blocks)


def as_json(data):
    return json.dumps(data, indent=2, ensure_ascii=False) + "\n"
