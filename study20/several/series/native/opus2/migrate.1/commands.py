"""What the commands do."""
import sys

from changes.compare import Impossible, compare
from changes.matching import match_schemas
from changes.report import json_report, text_report
from cli import Request
from docs import json_docs, markdown_docs
from history import current_schema, has_journal, journal_lines, record
from schema.formatter import format_schema
from schema.loader import BadSchema, load_schema
from schema.model import Schema
from sql.statements import sql_text


def emit(text: str) -> None:
    sys.stdout.write(text)


def check(schema: Schema) -> int:
    columns = 0
    indexes = 0
    for table in schema.tables:
        columns += len(table.columns)
        indexes += len(table.indexes)
    emit("ok, " + str(len(schema.tables)) + " tables, " + str(columns) + " columns, "
         + str(indexes) + " indexes\n")
    return 0


def sql(schema: Schema, dialect: str) -> int:
    empty = Schema()
    changes = compare(empty, schema, match_schemas(empty, schema))
    emit(sql_text(changes, dialect, empty.index_identities()))
    return 0


def diff(old: Schema, new: Schema, request: Request) -> int:
    matching = match_schemas(old, new)
    if request.down:
        matching = matching.reversed()
        previous = old
        old = new
        new = previous
    changes = compare(old, new, matching)
    if request.format == "json":
        emit(json_report(changes))
    elif request.format == "sql":
        text = sql_text(changes, request.dialect, old.index_identities())
        emit(text if len(changes) > 0 else "-- no changes\n")
    else:
        emit(text_report(changes))
    return 0


def make(request: Request) -> int:
    path = request.arguments[0]
    title = request.arguments[1]
    old = current_schema(request.folder)
    new = load_schema(path)
    matching = match_schemas(old, new)
    changes = compare(old, new, matching)
    if request.dry_run or len(changes) == 0:
        emit(text_report(changes))
        return 0
    backwards = compare(new, old, matching.reversed())
    up = sql_text(changes, request.dialect, old.index_identities())
    down = sql_text(backwards, request.dialect, new.index_identities())
    written = record(request.folder, title, request.dialect, up, down,
                     format_schema(new), len(changes))
    emit(text_report(changes))
    for name in written:
        emit("wrote " + name + "\n")
    return 0


def log(folder: str) -> int:
    if not has_journal(folder):
        emit("no migrations\n")
        return 0
    for line in journal_lines(folder):
        emit(line + "\n")
    return 0


def run_checked(request: Request) -> int:
    command = request.command
    if command == "log":
        return log(request.folder)
    if command == "make":
        return make(request)
    schema = load_schema(request.arguments[0])
    if command == "check":
        return check(schema)
    if command == "format":
        emit(format_schema(schema))
        return 0
    if command == "docs":
        emit(json_docs(schema) if request.format == "json" else markdown_docs(schema))
        return 0
    if command == "sql":
        return sql(schema, request.dialect)
    return diff(schema, load_schema(request.arguments[1]), request)


def run_command(request: Request) -> int:
    try:
        return run_checked(request)
    except BadSchema as problem:
        emit(str(problem))
        return 3
    except Impossible as problem:
        emit(str(problem) + "\n")
        return 4
    except OSError:
        sys.stderr.write("cannot read or write " + request.folder + "\n")
        return 3
