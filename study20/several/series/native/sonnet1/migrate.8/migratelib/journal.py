"""The folder of migrations: its journal and the files of each migration."""
import os

from migratelib.changes import compare
from migratelib.errors import Failure
from migratelib.files import make_folder
from migratelib.files import write_lines
from migratelib.reader import read_text
from migratelib.render import schema_lines
from migratelib.sql import sql_lines

# What the names of the files of a migration end with.
SUFFIXES = [".up.sql", ".down.sql", ".before.txt"]


def schema_path(folder):
    return folder + "/schema.txt"


def journal_path(folder):
    return folder + "/journal.txt"


def before_path(folder, title):
    return folder + "/" + title + ".before.txt"


def read_journal(folder):
    """The lines of the journal; none if there is no journal."""
    path = journal_path(folder)
    if not os.path.exists(path):
        return []
    content = read_text(path)
    if content is None:
        raise Failure(4, ["cannot read " + path])
    lines = content.split("\n")
    if lines[-1] == "":
        lines.pop()
    return lines


def title_of(line):
    """The NNNN_TITLE of a line of the journal."""
    return line.split(" ")[0]


def remove_file(path):
    try:
        if os.path.exists(path):
            os.remove(path)
    except OSError:
        raise Failure(4, ["cannot write " + path])


def take_back(folder, journal, count):
    """Delete the last `count` migrations; returns the lines that are left."""
    left = journal[:len(journal) - count]
    for line in journal[len(left):]:
        for suffix in SUFFIXES:
            remove_file(folder + "/" + title_of(line) + suffix)
    if len(left) > 0:
        write_lines(journal_path(folder), left)
    else:
        remove_file(journal_path(folder))
    return left


def write_migration(folder, journal, name, dialect, old, new, changes, matching):
    """Write the files of the migration from `old` to `new` and add it to the journal.

    Returns the lines that tell which files were written.
    """
    back = compare(new, old, matching.reversed())
    title = str(len(journal) + 1).zfill(4) + "_" + name
    make_folder(folder)
    suffix = " (" + dialect + ")"
    paths = [folder + "/" + title + ending for ending in SUFFIXES]
    write_lines(paths[0], ["-- " + title + " up" + suffix] + sql_lines(dialect, old, changes))
    write_lines(paths[1], ["-- " + title + " down" + suffix] + sql_lines(dialect, new, back))
    write_lines(paths[2], schema_lines(old))
    journal.append(title + " " + dialect + " " + str(len(changes)))
    write_lines(journal_path(folder), journal)
    return ["wrote " + path for path in paths]
