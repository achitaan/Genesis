"""What the commands do."""
import sys

from changes.compare import Comparison, compare
from changes.report import json_report, text_report
from cli import Request
from docs import json_docs, markdown_docs
from history import TooFewMigrations
from migrations import log, make, squash, undo
from output import emit
from risks.find import find_risks
from risks.report import json_risks, text_risks
from schema.formatter import format_schema
from schema.loader import BadSchema, load_schema
from schema.model import Schema
from sql.statements import comparison_sql


def check(schema: Schema) -> int:
    columns = 0
    indexes = 0
    for table in schema.tables:
        columns += len(table.columns)
        indexes += len(table.indexes)
    emit("ok, " + str(len(schema.tables)) + " tables, " + str(columns) + " columns, "
         + str(indexes) + " indexes\n")
    return 0


def files(schema: Schema) -> int:
    for position in range(len(schema.files)):
        count = len([table for table in schema.tables if table.file == position])
        emit(schema.files[position] + ": " + str(count) + " tables\n")
    return 0


def sql(schema: Schema, dialect: str) -> int:
    emit(comparison_sql(compare(Schema(), schema), dialect))
    return 0


def diff(comparison: Comparison, request: Request) -> int:
    changes = comparison.changes
    if request.format == "json":
        emit(json_report(changes))
    elif request.format == "sql":
        text = comparison_sql(comparison, request.dialect)
        emit(text if len(changes) > 0 else "-- no changes\n")
    else:
        emit(text_report(changes))
    return 0


def risks(comparison: Comparison, request: Request) -> int:
    found = find_risks(comparison)
    emit(json_risks(found) if request.format == "json" else text_risks(found))
    return 0


def run_checked(request: Request) -> int:
    command = request.command
    if command == "log":
        return log(request.folder)
    if command == "make":
        return make(request)
    if command == "undo":
        return undo(request.folder, int(request.arguments[0]) if len(request.arguments) > 0 else 1)
    if command == "squash":
        return squash(request)
    schema = load_schema(request.arguments[0])
    if command == "check":
        return check(schema)
    if command == "format":
        emit(format_schema(schema))
        return 0
    if command == "files":
        return files(schema)
    if command == "docs":
        emit(json_docs(schema) if request.format == "json" else markdown_docs(schema))
        return 0
    if command == "sql":
        return sql(schema, request.dialect)
    comparison = compare(schema, load_schema(request.arguments[1]))
    if request.down:
        comparison = comparison.reversed()
    if command == "risks":
        return risks(comparison, request)
    return diff(comparison, request)


def run_command(request: Request) -> int:
    try:
        return run_checked(request)
    except BadSchema as problem:
        emit(str(problem))
        return 3
    except TooFewMigrations as problem:
        emit(str(problem) + "\n")
        return 4
    except OSError:
        sys.stderr.write("cannot read or write " + request.folder + "\n")
        return 3
