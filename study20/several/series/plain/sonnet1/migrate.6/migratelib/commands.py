"""The commands. Each returns the lines to print."""
import os

from migratelib.changes import compare
from migratelib.docs import description
from migratelib.docs import markdown_lines
from migratelib.errors import Failure
from migratelib.files import load_schema
from migratelib.files import make_folder
from migratelib.files import read_text
from migratelib.files import write_lines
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


def journal_lines(path):
    content = read_text(path)
    if content is None:
        raise Failure(4, ["cannot read " + path])
    lines = content.split("\n")
    if lines[-1] == "":
        lines.pop()
    return lines


def make(request):
    folder = request.folder
    schema_path = folder + "/schema.txt"
    journal_path = folder + "/journal.txt"
    old = load_schema(schema_path, True)
    new = load_schema(request.arguments[0])
    matching = match_schemas(old, new)
    changes = compare(old, new, matching)
    output = text_lines(changes)
    found = find_risks(old, matching, changes)
    if request.dry_run:
        return output + (risk_lines(found) if found else [])
    if len(changes) == 0:
        return output
    if found and not request.accept:
        raise Failure(4, output + risk_lines(found) + ["not made, use --accept"])
    back = compare(new, old, matching.reversed())
    journal = []
    if os.path.exists(journal_path):
        journal = journal_lines(journal_path)
    title = str(len(journal) + 1).zfill(4) + "_" + request.arguments[1]
    make_folder(folder)
    suffix = " (" + request.dialect + ")"
    up_path = folder + "/" + title + ".up.sql"
    down_path = folder + "/" + title + ".down.sql"
    write_lines(up_path, ["-- " + title + " up" + suffix] + sql_lines(request.dialect, old, changes))
    write_lines(down_path, ["-- " + title + " down" + suffix] + sql_lines(request.dialect, new, back))
    write_lines(schema_path, schema_lines(new))
    journal.append(title + " " + request.dialect + " " + str(len(changes)))
    write_lines(journal_path, journal)
    output.append("wrote " + up_path)
    output.append("wrote " + down_path)
    return output


def log(request):
    path = request.folder + "/journal.txt"
    if not os.path.exists(path):
        return ["no migrations"]
    return journal_lines(path)
