"""Reading and writing text files."""

import os

from recipes.words import normalize


class Line:
    """A line that counts, with its number in the file."""

    def __init__(self, number: int, text: str) -> None:
        self.number = number
        self.text = text


def read_lines(path: str) -> list[Line] | None:
    """The normalized lines without empty ones and comments, or None if
    the file does not exist."""
    if not os.path.isfile(path):
        return None
    with open(path, encoding="utf-8") as file:
        content = file.read()
    result: list[Line] = []
    number = 0
    for raw in content.split("\n"):
        number += 1
        text = normalize(raw)
        if text != "" and not text.startswith("#"):
            result.append(Line(number, text))
    return result


def write_text(path: str, content: str) -> None:
    """Replaces the file; missing folders are made."""
    folder = os.path.dirname(path)
    if folder != "":
        os.makedirs(folder, exist_ok=True)
    with open(path, "w", encoding="utf-8") as file:
        file.write(content)
