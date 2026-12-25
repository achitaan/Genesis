"""The commands on a folder of migrations. Each returns the lines to print."""
import os

from migratelib.changes import compare
from migratelib.errors import Failure
from migratelib.files import load_schema
from migratelib.files import write_lines
from migratelib.journal import before_path
from migratelib.journal import journal_path
from migratelib.journal import read_journal
from migratelib.journal import schema_path
from migratelib.journal import take_back
from migratelib.journal import title_of
from migratelib.journal import write_migration
from migratelib.render import risk_lines
from migratelib.render import schema_lines
from migratelib.render import text_lines
from migratelib.renames import match_schemas
from migratelib.risks import find_risks


def make(request):
    folder = request.folder
    old = load_schema(schema_path(folder), True)
    new = load_schema(request.arguments[0])
    matching = match_schemas(old, new)
    changes = compare(old, new, matching)
    output = text_lines(changes)
    found = find_risks(old, matching, changes)
    if request.dry_run:
        if len(found) > 0:
            output.extend(risk_lines(found))
        return output
    if len(changes) == 0:
        return output
    if len(found) > 0 and not request.accept:
        output.extend(risk_lines(found))
        output.append("not made, use --accept")
        raise Failure(4, output)
    journal = read_journal(folder)
    written = write_migration(folder, journal, request.arguments[1], request.dialect,
                              old, new, changes, matching)
    write_lines(schema_path(folder), schema_lines(new))
    output.extend(written)
    return output


def journal_with(folder, count):
    """The lines of the journal, which must be at least `count`."""
    journal = read_journal(folder)
    if len(journal) < count:
        raise Failure(4, ["only " + str(len(journal)) + " migrations"])
    return journal


def schema_before(folder, journal, count):
    """The schema before the last `count` migrations."""
    oldest = journal[len(journal) - count]
    return load_schema(before_path(folder, title_of(oldest)))


def undo(request):
    folder = request.folder
    count = request.count
    journal = journal_with(folder, count)
    before = schema_before(folder, journal, count)
    write_lines(schema_path(folder), schema_lines(before))
    undone = journal[len(journal) - count:]
    take_back(folder, journal, count)
    return ["undid " + title_of(line) for line in reversed(undone)]


def squash(request):
    folder = request.folder
    count = request.count
    journal = journal_with(folder, count)
    new = load_schema(schema_path(folder), True)
    old = schema_before(folder, journal, count)
    matching = match_schemas(old, new)
    changes = compare(old, new, matching)
    left = take_back(folder, journal, count)
    output = text_lines(changes)
    if len(changes) > 0:
        output.extend(write_migration(folder, left, request.arguments[1], request.dialect,
                                      old, new, changes, matching))
    return output


def log(request):
    if not os.path.exists(journal_path(request.folder)):
        return ["no migrations"]
    return read_journal(request.folder)
