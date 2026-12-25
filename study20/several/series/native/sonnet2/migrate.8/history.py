"""The folder with the migrations made so far."""

import os

from files import make_folder, read_text, remove_file, write_text
from schema.model import Schema
from schema.reader import read_schema
from schema.writer import format_schema


class History:
    def __init__(self, folder: str) -> None:
        self.folder = folder

    def schema(self) -> Schema:
        """The schema after the last migration; without tables at first."""
        path = self._path("schema.txt")
        if not os.path.exists(path):
            return Schema()
        return read_schema(path)

    def schema_before(self, name: str) -> Schema:
        """The schema before a migration; its file must exist."""
        return read_schema(self._path(name + ".before.txt"))

    def save_schema(self, schema: Schema) -> None:
        write_text(self._path("schema.txt"), format_schema(schema))

    def journal(self) -> list[str] | None:
        """The lines of the journal, or None if there is none."""
        content = read_text(self._path("journal.txt"))
        if content is None:
            return None
        return content.splitlines()

    def entries(self) -> list[str]:
        """The lines of the journal; none if there is no journal."""
        return self.journal() or []

    def write_migration(
        self, title: str, dialect: str, up: list[str], down: list[str], before: Schema, count: int
    ) -> str:
        """Writes the three files of a migration and its line in the journal;
        returns the lines that tell what was written."""
        lines = self.entries()
        name = f"{len(lines) + 1:04d}_{title}"
        make_folder(self.folder)
        paths = [
            self._write_script(name, "up", dialect, up),
            self._write_script(name, "down", dialect, down),
            self._path(name + ".before.txt"),
        ]
        write_text(paths[2], format_schema(before))
        self._write_journal(lines + [f"{name} {dialect} {count}"])
        return "".join([f"wrote {path}\n" for path in paths])

    def take_back(self, number: int) -> list[str]:
        """Takes the last migrations out of the journal and deletes their
        files; returns their names, the last one first."""
        lines = self.entries()
        kept = len(lines) - number
        names = [migration_name(line) for line in lines[kept:]]
        names.reverse()
        if kept == 0:
            remove_file(self._path("journal.txt"))
        else:
            self._write_journal(lines[:kept])
        for name in names:
            for ending in [".up.sql", ".down.sql", ".before.txt"]:
                remove_file(self._path(name + ending))
        return names

    def _write_script(self, name: str, way: str, dialect: str, sql: list[str]) -> str:
        """Writes the script for one way, up or down; returns its path."""
        path = self._path(f"{name}.{way}.sql")
        lines = [f"-- {name} {way} ({dialect})"] + sql
        write_text(path, "\n".join(lines) + "\n")
        return path

    def _write_journal(self, lines: list[str]) -> None:
        write_text(self._path("journal.txt"), "\n".join(lines) + "\n")

    def _path(self, name: str) -> str:
        return self.folder + "/" + name


def migration_name(line: str) -> str:
    """The first word of a line of the journal."""
    words = line.split()
    return words[0] if words else ""
