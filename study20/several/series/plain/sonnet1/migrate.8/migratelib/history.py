"""The folder of the migrations made so far: schema.txt, journal.txt and files."""
import os

from migratelib.changes import compare
from migratelib.errors import Failure
from migratelib.files import load_schema
from migratelib.files import make_folder
from migratelib.files import read_text
from migratelib.files import remove_file
from migratelib.files import write_lines
from migratelib.render import schema_lines
from migratelib.renames import match_schemas
from migratelib.sql import sql_lines

# What the files of a migration NNNN_TITLE end with.
UP = ".up.sql"
DOWN = ".down.sql"
BEFORE = ".before.txt"


class History:
    def __init__(self, folder):
        self.folder = folder
        self.schema_path = folder + "/schema.txt"
        self.journal_path = folder + "/journal.txt"

    def path(self, name, ending):
        return self.folder + "/" + name + ending

    def journal(self):
        """The lines of the journal, one per migration; none if it is missing."""
        if not os.path.exists(self.journal_path):
            return []
        content = read_text(self.journal_path)
        if content is None:
            raise Failure(4, ["cannot read " + self.journal_path])
        lines = content.split("\n")
        if lines[-1] == "":
            lines.pop()
        return lines

    def journal_with_at_least(self, count):
        journal = self.journal()
        if len(journal) < count:
            raise Failure(4, ["only " + str(len(journal)) + " migrations"])
        return journal

    def schema(self):
        """The schema after the last migration."""
        return load_schema(self.schema_path, True)

    def schema_before(self, line):
        """The schema before the migration of this line of the journal."""
        return load_schema(self.path(migration_name(line), BEFORE))

    def write_schema(self, schema):
        write_lines(self.schema_path, schema_lines(schema))

    def write_migration(self, journal, title, dialect, old, new, changes, back):
        """Adds a migration after those of `journal`; returns what to print."""
        name = str(len(journal) + 1).zfill(4) + "_" + title
        make_folder(self.folder)
        suffix = " (" + dialect + ")"
        contents = [
            (UP, ["-- " + name + " up" + suffix] + sql_lines(dialect, old, changes)),
            (DOWN, ["-- " + name + " down" + suffix] + sql_lines(dialect, new, back)),
            (BEFORE, schema_lines(old)),
        ]
        output = []
        for ending, lines in contents:
            write_lines(self.path(name, ending), lines)
            output.append("wrote " + self.path(name, ending))
        write_lines(self.journal_path, journal + [name + " " + dialect + " " + str(len(changes))])
        return output

    def remove_last(self, journal, count):
        """Takes away the last migrations, lines and files.

        Returns the lines of the journal that are left and the names of those
        taken away, the last one first.
        """
        left = journal[:-count]
        names = [migration_name(line) for line in reversed(journal[-count:])]
        if left:
            write_lines(self.journal_path, left)
        else:
            remove_file(self.journal_path)
        for name in names:
            for ending in (UP, DOWN, BEFORE):
                remove_file(self.path(name, ending))
        return left, names


def migration_name(line):
    """NNNN_TITLE, the first word of a line of the journal."""
    return line.split(" ")[0]


def changes_both_ways(old, new):
    """The changes from `old` to `new` and those of the way back."""
    matching = match_schemas(old, new)
    return matching, compare(old, new, matching), compare(new, old, matching.reversed())
