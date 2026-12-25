"""Reading and writing text files."""

import os


def read_text(path: str) -> str | None:
    """The content, or None if there is no file that can be read."""
    if not os.path.isfile(path):
        return None
    try:
        with open(path, encoding="utf-8") as file:
            return file.read()
    except (OSError, UnicodeDecodeError):
        return None


def write_text(path: str, content: str) -> None:
    with open(path, "w", encoding="utf-8") as file:
        file.write(content)


def make_folder(path: str) -> None:
    os.makedirs(path, exist_ok=True)
