"""The commands. Each returns the lines to print."""
import os

from migratelib.changes import compare
from migratelib.docs import description
from migratelib.docs import markdown_lines
from migratelib.errors import Failure
from migratelib.files import load_schema
from migratelib.history import History
from migratelib.history import changes_both_ways
from migratelib.render import json_lines
from migratelib.render import json_text_lines
from migratelib.render import risk_json_lines
from migratelib.render import risk_lines
from migratelib.render import schema_lines
from migratelib.render import text_lines
from migratelib.renames import match_schemas
from migratelib.risks import find_risks
from migratelib.schema import Schema
from migratelib.sql import sql_lines


def check(request):
    schema = load_schema(request.arguments[0])
    columns = sum([len(table.columns) for table in schema.tables])
    return ["ok, " + str(len(schema.tables)) + " tables, " + str(columns) + " columns, "
            + str(len(schema.indexes())) + " indexes"]


def files(request):
    schema = load_schema(request.arguments[0])
    counts = [0] * len(schema.files)
    for table in schema.tables:
        counts[table.source] += 1
    return [name + ": " + str(count) + " tables" for name, count in zip(schema.files, counts)]


def format_schema(request):
    return schema_lines(load_schema(request.arguments[0]))


def docs(request):
    schema = load_schema(request.arguments[0])
    if request.style == "json":
        return json_text_lines(description(schema))
    return markdown_lines(schema)


def sql(request):
    new = load_schema(request.arguments[0])
    old = Schema()
    return sql_lines(request.dialect, old, compare(old, new, match_schemas(old, new)))


def compare_files(request):
    """The older side, the matching and the changes for two files, as --down says."""
    old = load_schema(request.arguments[0])
    new = load_schema(request.arguments[1])
    matching = match_schemas(old, new)
    if request.down:
        matching = matching.reversed()
        old, new = new, old
    return old, matching, compare(old, new, matching)


def diff(request):
    old, _, changes = compare_files(request)
    if request.style == "json":
        return json_lines(changes)
    if request.style == "sql":
        if len(changes) == 0:
            return ["-- no changes"]
        return sql_lines(request.dialect, old, changes)
    return text_lines(changes)


def risks(request):
    old, matching, changes = compare_files(request)
    found = find_risks(old, matching, changes)
    if request.style == "json":
        return risk_json_lines(found)
    return risk_lines(found)


def make(request):
    history = History(request.folder)
    old = history.schema()
    new = load_schema(request.arguments[0])
    matching, changes, back = changes_both_ways(old, new)
    output = text_lines(changes)
    found = find_risks(old, matching, changes)
    if request.dry_run:
        return output + (risk_lines(found) if found else [])
    if len(changes) == 0:
        return output
    if found and not request.accept:
        raise Failure(4, output + risk_lines(found) + ["not made, use --accept"])
    journal = history.journal()
    title = request.arguments[1]
    output += history.write_migration(journal, title, request.dialect, old, new, changes, back)
    history.write_schema(new)
    return output


def undo(request):
    history = History(request.folder)
    journal = history.journal_with_at_least(request.count)
    before = history.schema_before(journal[-request.count])
    history.write_schema(before)
    _, names = history.remove_last(journal, request.count)
    return ["undid " + name for name in names]


def squash(request):
    history = History(request.folder)
    journal = history.journal_with_at_least(request.count)
    new = history.schema()
    old = history.schema_before(journal[-request.count])
    _, changes, back = changes_both_ways(old, new)
    left, _ = history.remove_last(journal, request.count)
    output = text_lines(changes)
    if len(changes) == 0:
        return output
    title = request.arguments[1]
    return output + history.write_migration(left, title, request.dialect, old, new, changes, back)


def log(request):
    history = History(request.folder)
    if not os.path.exists(history.journal_path):
        return ["no migrations"]
    return history.journal()
