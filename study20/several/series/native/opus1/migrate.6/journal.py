"""The folder with the migrations made so far."""

import os

from schema.checker import load_schema
from schema.model import Schema


def _write_lines(path: str, lines: list[str]) -> None:
    with open(path, "w", encoding="utf-8") as file:
        file.write("".join([line + "\n" for line in lines]))


class Journal:
    def __init__(self, folder: str) -> None:
        self.folder = folder
        self.schema_path = f"{folder}/schema.txt"
        self.journal_path = f"{folder}/journal.txt"

    def exists(self) -> bool:
        return os.path.exists(self.journal_path)

    def entries(self) -> list[str]:
        """The lines of the journal; none if it does not exist."""
        if not self.exists():
            return []
        with open(self.journal_path, encoding="utf-8") as file:
            text = file.read()
        lines = text.split("\n")
        if lines[-1] == "":
            lines.pop()
        return lines

    def load_schema(self) -> Schema:
        """The schema that the migrations so far lead to."""
        if not os.path.exists(self.schema_path):
            return Schema([], [])
        return load_schema(self.schema_path)

    def next_name(self, title: str) -> str:
        number = len(self.entries()) + 1
        return f"{str(number).rjust(4, '0')}_{title}"

    def script_path(self, name: str, direction: str) -> str:
        return f"{self.folder}/{name}.{direction}.sql"

    def add(
        self, name: str, entry: str, up: list[str], down: list[str], schema: list[str]
    ) -> None:
        """Writes the files of a migration; the lists are their lines."""
        entries = self.entries() + [entry]
        os.makedirs(self.folder, exist_ok=True)
        _write_lines(self.script_path(name, "up"), up)
        _write_lines(self.script_path(name, "down"), down)
        _write_lines(self.schema_path, schema)
        _write_lines(self.journal_path, entries)
