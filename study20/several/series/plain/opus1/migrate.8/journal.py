"""The folder with the migrations made so far."""

import os
from dataclasses import dataclass

from errors import Refused
from schema.checker import load_schema
from schema.model import Schema

FILE_ENDINGS = ["up.sql", "down.sql", "before.txt"]


def _write_lines(path: str, lines: list[str]) -> None:
    with open(path, "w", encoding="utf-8") as file:
        file.write("".join([line + "\n" for line in lines]))


@dataclass
class Migration:
    """What is written for a migration; the lists are the lines of its files."""

    name: str  # NNNN_TITLE
    entry: str  # the line in the journal
    up: list[str]
    down: list[str]
    before: list[str]  # the schema before it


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
            return Schema([])
        return load_schema(self.schema_path)

    def next_name(self, title: str) -> str:
        number = len(self.entries()) + 1
        return f"{str(number).rjust(4, '0')}_{title}"

    def last_names(self, count: int) -> list[str]:
        """The names of the last migrations, the oldest first."""
        entries = self.entries()
        if len(entries) < count:
            raise Refused(f"only {len(entries)} migrations")
        return [entry.partition(" ")[0] for entry in entries[-count:]]

    def _paths(self, name: str) -> list[str]:
        """The files of a migration: up, down and before."""
        return [f"{self.folder}/{name}.{ending}" for ending in FILE_ENDINGS]

    def load_schema_before(self, name: str) -> Schema:
        """The schema as it was before this migration."""
        return load_schema(self._paths(name)[-1])

    def add(self, migration: Migration) -> list[str]:
        """Writes the files of a migration and its entry; returns their names."""
        entries = self.entries() + [migration.entry]
        os.makedirs(self.folder, exist_ok=True)
        paths = self._paths(migration.name)
        for path, lines in zip(paths, [migration.up, migration.down, migration.before]):
            _write_lines(path, lines)
        _write_lines(self.journal_path, entries)
        return paths

    def write_schema(self, lines: list[str]) -> None:
        _write_lines(self.schema_path, lines)

    def remove_last(self, count: int) -> None:
        """Takes the last migrations out of the journal and deletes their files."""
        names = self.last_names(count)
        entries = self.entries()[:-count]
        if entries:
            _write_lines(self.journal_path, entries)
        else:
            os.remove(self.journal_path)
        for name in names:
            for path in self._paths(name):
                if os.path.exists(path):
                    os.remove(path)
