"""The folder with the migrations made so far."""

import os

from errors import NotPossible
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

    def _paths(self, name: str) -> list[str]:
        """The files of a migration: the way up, the way down and the schema before it."""
        endings = ["up.sql", "down.sql", "before.txt"]
        return [f"{self.folder}/{name}.{ending}" for ending in endings]

    def add(
        self, name: str, entry: str, up: list[str], down: list[str], before: list[str]
    ) -> list[str]:
        """Writes the files of a migration, given as lines; returns their paths."""
        entries = self.entries() + [entry]
        os.makedirs(self.folder, exist_ok=True)
        paths = self._paths(name)
        _write_lines(paths[0], up)
        _write_lines(paths[1], down)
        _write_lines(paths[2], before)
        _write_lines(self.journal_path, entries)
        return paths

    def write_schema(self, lines: list[str]) -> None:
        _write_lines(self.schema_path, lines)

    def last_names(self, count: int) -> list[str]:
        """The names of the last migrations, the oldest first."""
        entries = self.entries()
        if len(entries) < count:
            raise NotPossible(f"only {len(entries)} migrations")
        return [entry.split(" ")[0] for entry in entries[len(entries) - count :]]

    def load_schema_before(self, name: str) -> Schema:
        """The schema that a migration started from."""
        return load_schema(self._paths(name)[2])

    def remove_last(self, count: int) -> None:
        """Takes the last migrations out of the journal and deletes their files."""
        for name in self.last_names(count):
            for path in self._paths(name):
                if os.path.exists(path):
                    os.remove(path)
        entries = self.entries()
        left = entries[: len(entries) - count]
        if left:
            _write_lines(self.journal_path, left)
        else:
            os.remove(self.journal_path)
