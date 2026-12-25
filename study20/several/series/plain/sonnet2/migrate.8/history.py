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

    def set_schema(self, schema: Schema) -> None:
        make_folder(self.folder)
        write_text(self._path("schema.txt"), format_schema(schema))

    def schema_before(self, name: str) -> Schema:
        """The schema before a migration, from its file, which must exist."""
        return read_schema(self._path(name + ".before.txt"))

    def journal(self) -> list[str] | None:
        """The lines of the journal, or None if there is none."""
        content = read_text(self._path("journal.txt"))
        if content is None:
            return None
        return content.splitlines()

    def write_migration(
        self,
        title: str,
        dialect: str,
        before: Schema,
        up: list[str],
        down: list[str],
        changes: int,
    ) -> list[str]:
        """Writes the files of a new migration and adds it to the journal.

        Returns the paths of the files.
        """
        lines = self.journal() or []
        name = f"{len(lines) + 1:04d}_{title}"
        make_folder(self.folder)
        paths: list[str] = []
        for way, sql in [("up", up), ("down", down)]:
            path = self._path(f"{name}.{way}.sql")
            text = [f"-- {name} {way} ({dialect})"] + sql
            write_text(path, "\n".join(text) + "\n")
            paths.append(path)
        path = self._path(name + ".before.txt")
        write_text(path, format_schema(before))
        paths.append(path)
        self._write_journal(lines + [f"{name} {dialect} {changes}"])
        return paths

    def remove_last(self, count: int) -> list[str]:
        """Takes the last migrations out of the journal and deletes their files.

        Returns their names, the last one first.
        """
        lines = self.journal() or []
        names = [migration_name(line) for line in reversed(lines[-count:])]
        for name in names:
            for ending in [".up.sql", ".down.sql", ".before.txt"]:
                remove_file(self._path(name + ending))
        self._write_journal(lines[:-count])
        return names

    def _write_journal(self, lines: list[str]) -> None:
        """A journal without lines is no file at all."""
        path = self._path("journal.txt")
        if lines:
            write_text(path, "\n".join(lines) + "\n")
        else:
            remove_file(path)

    def _path(self, name: str) -> str:
        return self.folder + "/" + name


def migration_name(line: str) -> str:
    """The NNNN_TITLE of a line of the journal."""
    words = line.split()
    return words[0] if words else ""
