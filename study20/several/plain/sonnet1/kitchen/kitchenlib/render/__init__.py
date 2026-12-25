"""Output in the text, markdown and json formats."""
import json


def to_json(data):
    return json.dumps(data, indent=2, ensure_ascii=False) + "\n"


def to_lines(lines):
    return "".join(line + "\n" for line in lines)


def join_parts(parts):
    """Markdown: parts (lists of lines) with one empty line between them."""
    return "\n".join(to_lines(part) for part in parts)
