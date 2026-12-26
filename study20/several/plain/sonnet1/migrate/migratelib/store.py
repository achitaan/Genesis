"""The folder of migrations: schema.txt, journal.txt and the SQL files."""
import os


class Store:
    def __init__(self, folder):
        self.folder = folder

    def path(self, name):
        return self.folder + "/" + name

    @property
    def schema_path(self):
        return self.path("schema.txt")

    def journal(self):
        """The lines of the journal, or None if there is none."""
        try:
            with open(self.path("journal.txt"), encoding="utf-8",
                      errors="surrogateescape", newline="") as handle:
                text = handle.read()
        except FileNotFoundError:
            return None
        lines = text.split("\n")
        if lines[-1] == "":
            lines.pop()
        return lines

    def write(self, name, text):
        os.makedirs(self.folder, exist_ok=True)
        with open(self.path(name), "w", encoding="utf-8",
                  errors="surrogateescape", newline="") as handle:
            handle.write(text)

    def record(self, entry):
        lines = (self.journal() or []) + [entry]
        self.write("journal.txt", "".join(line + "\n" for line in lines))
