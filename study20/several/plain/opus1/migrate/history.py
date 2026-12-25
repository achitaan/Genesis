"""The folder with the migrations made so far."""

import os

from schema import read_schema
from schema.writer import schema_lines
from textfiles import join_lines, read_text, split_lines, write_text


class History:
    def __init__(self, folder):
        self._folder = folder
        self._journal = f"{folder}/journal.txt"
        self._schema = f"{folder}/schema.txt"

    def journal_lines(self):
        """The lines of the journal, or None if there is no journal."""
        if not os.path.exists(self._journal):
            return None
        return split_lines(read_text(self._journal))

    def read_schema(self):
        """The schema after the last migration."""
        return read_schema(self._schema, may_be_missing=True)

    def add(self, title, dialect, schema, up, down, count):
        """Records a migration of count changes that leads to schema.

        up and down are the lines of SQL. Returns the paths of their files.
        """
        journal = self.journal_lines() or []
        name = f"{len(journal) + 1:04d}_{title}"
        os.makedirs(self._folder, exist_ok=True)
        paths = []
        for direction, lines in (("up", up), ("down", down)):
            path = f"{self._folder}/{name}.{direction}.sql"
            heading = f"-- {name} {direction} ({dialect})"
            write_text(path, join_lines([heading, *lines]))
            paths.append(path)
        write_text(self._schema, join_lines(schema_lines(schema)))
        write_text(self._journal, join_lines([*journal, f"{name} {dialect} {count}"]))
        return paths
