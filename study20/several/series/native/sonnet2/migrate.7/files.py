"""Reading and writing text files."""

import os


def read_text(path: str) -> str | None:
    """The content, or None if the file does not exist."""
    if not os.path.isfile(path):
        return None
    with open(path, encoding="utf-8") as file:
        return file.read()


def write_text(path: str, content: str) -> None:
    with open(path, "w", encoding="utf-8") as file:
        file.write(content)


def make_folder(path: str) -> None:
    os.makedirs(path, exist_ok=True)


def remove_file(path: str) -> None:
    """Deletes a file if it exists."""
    if os.path.isfile(path):
        os.remove(path)
