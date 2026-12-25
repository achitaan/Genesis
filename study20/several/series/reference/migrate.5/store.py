"""The folder with the migrations made so far."""

import os

from reader import read_schema, standard_form


class Store:
    def __init__(self, folder):
        self.folder = folder
        self.schema_path = f"{folder}/schema.txt"
        self.journal_path = f"{folder}/journal.txt"

    def schema(self):
        return read_schema(self.schema_path, optional=True)

    def journal(self):
        try:
            with open(self.journal_path, encoding="ascii") as handle:
                return handle.read().splitlines()
        except OSError:
            return []

    def add(self, title, dialect, count, scripts, schema):
        """Write one migration; scripts is {"up": lines, "down": lines}."""
        journal = self.journal()
        name = f"{len(journal) + 1:04d}_{title}"
        journal.append(f"{name} {dialect} {count}")
        os.makedirs(self.folder, exist_ok=True)
        paths = []
        for way, lines in scripts.items():
            paths.append(f"{self.folder}/{name}.{way}.sql")
            self._write(paths[-1], [f"-- {name} {way} ({dialect})"] + lines)
        self._write(self.schema_path, standard_form(schema))
        self._write(self.journal_path, journal)
        return paths

    @staticmethod
    def _write(path, lines):
        with open(path, "w", encoding="ascii", newline="\n") as handle:
            handle.write("".join(line + "\n" for line in lines))
