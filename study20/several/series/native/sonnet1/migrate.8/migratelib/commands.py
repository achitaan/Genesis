"""The commands on schema files. Each returns the lines to print."""
from migratelib.changes import compare
from migratelib.docs import docs_json_lines
from migratelib.docs import markdown_lines
from migratelib.files import load_schema
from migratelib.render import json_lines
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


def format_schema(request):
    return schema_lines(load_schema(request.arguments[0]))


def sql(request):
    new = load_schema(request.arguments[0])
    old = Schema()
    return sql_lines(request.dialect, old, compare(old, new, match_schemas(old, new)))


def files(request):
    schema = load_schema(request.arguments[0])
    lines = []
    for file in range(len(schema.files)):
        count = len([table for table in schema.tables if table.place.file == file])
        lines.append(schema.files[file] + ": " + str(count) + " tables")
    return lines


def docs(request):
    schema = load_schema(request.arguments[0])
    if request.style == "json":
        return docs_json_lines(schema)
    return markdown_lines(schema)


def compare_files(request):
    """The changes from the file OLD to NEW, or back with --down.

    Returns the schema the changes start from, the matching and the changes.
    """
    old = load_schema(request.arguments[0])
    new = load_schema(request.arguments[1])
    matching = match_schemas(old, new)
    if request.down:
        matching = matching.reversed()
        old, new = new, old
    return (old, matching, compare(old, new, matching))


def risks(request):
    old, matching, changes = compare_files(request)
    found = find_risks(old, matching, changes)
    if request.style == "json":
        return risk_json_lines(found)
    return risk_lines(found)


def diff(request):
    old, matching, changes = compare_files(request)
    if request.style == "json":
        return json_lines(changes)
    if request.style == "sql":
        if len(changes) == 0:
            return ["-- no changes"]
        return sql_lines(request.dialect, old, changes)
    return text_lines(changes)
