"""The folder with the migrations made so far."""

import os

from errors import REFUSED, Stop
from reader import read_schema, standard_form

ENDINGS = ("up.sql", "down.sql", "before.txt")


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

    def last(self, count):
        """The names of the last migrations, the oldest first."""
        names = [line.split()[0] for line in self.journal()]
        if len(names) < count:
            raise Stop(REFUSED, [f"only {len(names)} migrations"])
        return names[-count:]

    def _path(self, name, ending):
        return f"{self.folder}/{name}.{ending}"

    def before(self, name):
        """The schema before a migration."""
        return read_schema(self._path(name, "before.txt"))

    def remove(self, names):
        """Delete the last migrations with their lines in the journal."""
        journal = self.journal()[:-len(names)]
        if journal:
            self._write(self.journal_path, journal)
        else:
            os.remove(self.journal_path)
        for name in names:
            for ending in ENDINGS:
                if os.path.exists(self._path(name, ending)):
                    os.remove(self._path(name, ending))

    def set_schema(self, schema):
        self._write(self.schema_path, standard_form(schema))

    def add(self, title, dialect, count, scripts, old, schema):
        """Write one migration; scripts is {"up": lines, "down": lines}."""
        journal = self.journal()
        name = f"{len(journal) + 1:04d}_{title}"
        journal.append(f"{name} {dialect} {count}")
        os.makedirs(self.folder, exist_ok=True)
        paths = []
        for way, lines in scripts.items():
            paths.append(self._path(name, f"{way}.sql"))
            self._write(paths[-1], [f"-- {name} {way} ({dialect})"] + lines)
        paths.append(self._path(name, "before.txt"))
        self._write(paths[-1], standard_form(old))
        self.set_schema(schema)
        self._write(self.journal_path, journal)
        return paths

    @staticmethod
    def _write(path, lines):
        with open(path, "w", encoding="ascii", newline="\n") as handle:
            handle.write("".join(line + "\n" for line in lines))
