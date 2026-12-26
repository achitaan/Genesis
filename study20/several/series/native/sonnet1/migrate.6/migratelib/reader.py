"""Reading a schema file together with the files it includes."""
from migratelib.errors import Failure
from migratelib.parser import LineError
from migratelib.parser import include_path
from migratelib.parser import read_line
from migratelib.paths import included_name
from migratelib.paths import plain_name
from migratelib.schema import Place
from migratelib.schema import Schema


def read_text(path):
    """The content of a file, or None if it cannot be read."""
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as handle:
            return handle.read()
    except OSError:
        return None


class SchemaReader:
    """Gathers the tables of a file and of all it includes into one schema."""

    def __init__(self):
        self.schema = Schema()
        self.begun = set()  # the plain names of the files whose reading began

    def read_file(self, name, content):
        """Add the file `name`, as it is printed, with the text `content`."""
        file = len(self.schema.files)
        self.schema.files.append(name)
        self.begun.add(plain_name(name))
        table = None
        number = 0
        for raw in content.split("\n"):
            number += 1
            text = raw.replace("\t", " ").strip()
            if text == "" or text.startswith("#"):
                continue
            place = Place(file, number)
            try:
                if text.split(" ")[0] == "include":
                    self.include(name, include_path(text, place), place)
                    table = None
                else:
                    table = read_line(self.schema, table, text, place)
            except LineError as error:
                raise Failure(3, [self.schema.where(error.place) + ": syntax error"])

    def include(self, including, path, place):
        name = included_name(including, path)
        if name in self.begun:
            return
        content = read_text(name)
        if content is None:
            raise Failure(3, [self.schema.where(place) + ": cannot read " + name])
        self.read_file(name, content)
