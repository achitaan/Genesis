"""The folder with the migrations made so far."""

import os

from files import make_folder, read_text, write_text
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

    def journal(self) -> list[str] | None:
        """The lines of the journal, or None if there is none."""
        content = read_text(self._path("journal.txt"))
        if content is None:
            return None
        return content.splitlines()

    def next_name(self, title: str) -> str:
        """The name of the next migration, such as `0002_users`."""
        lines = self.journal()
        count = 0 if lines is None else len(lines)
        return f"{count + 1:04d}_{title}"

    def write_script(self, name: str, way: str, dialect: str, sql: list[str]) -> str:
        """Writes the script for one way, up or down; returns its path."""
        make_folder(self.folder)
        path = self._path(f"{name}.{way}.sql")
        lines = [f"-- {name} {way} ({dialect})"] + sql
        write_text(path, "\n".join(lines) + "\n")
        return path

    def record(self, schema: Schema, entry: str) -> None:
        """Makes schema the current one and adds a line to the journal."""
        write_text(self._path("schema.txt"), format_schema(schema))
        lines = self.journal() or []
        write_text(self._path("journal.txt"), "\n".join(lines + [entry]) + "\n")

    def _path(self, name: str) -> str:
        return self.folder + "/" + name
