"""The folder with the migrations made so far."""

import os

from schema.loader import load_schema
from schema.model import Schema
from textio import read_text, write_lines


class History:
    def __init__(self, folder):
        self._folder = folder
        self._schema_path = f"{folder}/schema.txt"
        self._journal_path = f"{folder}/journal.txt"

    def schema(self):
        """The schema after the last migration."""
        return load_schema(self._schema_path) if os.path.exists(self._schema_path) else Schema()

    def journal(self):
        """The lines of the journal, or None if there is no journal."""
        if not os.path.exists(self._journal_path):
            return None
        text = read_text(self._journal_path)
        return text.removesuffix("\n").split("\n") if text else []

    def add(self, title, dialect_name, up, down, change_count, schema):
        """Write a migration, given by lines of SQL, and return the paths of its files."""
        journal = self.journal() or []
        name = f"{len(journal) + 1:04d}_{title}"
        os.makedirs(self._folder, exist_ok=True)
        paths = []
        for direction, statements in (("up", up), ("down", down)):
            path = f"{self._folder}/{name}.{direction}.sql"
            write_lines(path, [f"-- {name} {direction} ({dialect_name})", *statements])
            paths.append(path)
        write_lines(self._schema_path, schema)
        write_lines(self._journal_path, [*journal, f"{name} {dialect_name} {change_count}"])
        return paths
