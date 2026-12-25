"""Building a schema from a file and the files that it includes."""
import os

from migratelib.errors import Failure
from migratelib.parser import LineError
from migratelib.parser import is_include
from migratelib.parser import numbered_lines
from migratelib.parser import parse_include
from migratelib.parser import read_line
from migratelib.schema import Schema


class Loader:
    """Reads files into one schema, each file only once."""

    def __init__(self, read_text):
        self.read_text = read_text  # gives the content of a file, or None
        self.schema = Schema()
        self.seen = set()  # names of the files whose reading has begun

    def read_file(self, name, content):
        """Adds the lines of a file, which is called `name` in messages."""
        self.seen.add(os.path.normpath(name))
        source = len(self.schema.files)
        self.schema.files.append(name)
        table = None
        for number, text in numbered_lines(content):
            try:
                if is_include(text):
                    table = None
                    self.include(name, number, parse_include(text, number))
                else:
                    table = read_line(self.schema, table, text, number)
                    table.source = source
            except LineError as error:
                # Errors of included files are failures already, so this one is ours.
                raise Failure(3, [name + ":" + str(error.line) + ": syntax error"])

    def include(self, name, number, path):
        """Carries out the line `include path` of the file `name`."""
        target = os.path.normpath(os.path.join(os.path.dirname(name), path))
        if target in self.seen:
            return
        content = self.read_text(target)
        if content is None:
            raise Failure(3, [name + ":" + str(number) + ": cannot read " + target])
        self.read_file(target, content)
