"""The folder of migrations: schema.txt, journal.txt and the SQL files."""
import os


class Folder:
    def __init__(self, directory):
        self.directory = directory

    def path(self, name):
        return f"{self.directory}/{name}"

    @property
    def schema_path(self):
        return self.path("schema.txt")

    def entries(self):
        """The lines of the journal, or None if there is none."""
        try:
            with open(self.path("journal.txt"), encoding="utf-8",
                      errors="surrogateescape") as stream:
                return stream.read().splitlines()
        except FileNotFoundError:
            return None

    def _write(self, name, text):
        with open(self.path(name), "w", encoding="utf-8",
                  errors="surrogateescape") as stream:
            stream.write(text)

    def record(self, title, dialect, count, up, down, schema_text):
        """Write a new migration; up and down are lines of SQL.

        Returns the paths of the two SQL files.
        """
        entries = self.entries() or []
        label = f"{len(entries) + 1:04d}_{title}"
        os.makedirs(self.directory, exist_ok=True)
        paths = []
        for way, lines in (("up", up), ("down", down)):
            name = f"{label}.{way}.sql"
            header = f"-- {label} {way} ({dialect})"
            self._write(name, "".join(line + "\n" for line in [header, *lines]))
            paths.append(self.path(name))
        self._write("schema.txt", schema_text)
        entries.append(f"{label} {dialect} {count}")
        self._write("journal.txt", "".join(line + "\n" for line in entries))
        return paths
