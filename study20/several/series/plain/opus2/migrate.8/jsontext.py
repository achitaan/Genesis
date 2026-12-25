"""The form in which the program writes json."""
import json


def json_text(value: object) -> str:
    """Two spaces per level, every element and member on a line of its own."""
    return json.dumps(value, indent=2, ensure_ascii=False) + "\n"
