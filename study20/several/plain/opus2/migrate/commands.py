"""Carrying out the requests of the command line."""

import commandline
from changes.matching import match_schemas
from changes.plan import plan_changes
from changes.report import REPORTS, text_lines
from history import History
from schema.formatter import format_schema
from schema.loader import load_schema
from schema.model import Schema
from sql.writer import sql_lines


def run_command(request):
    for line in _COMMANDS[type(request)](request):
        print(line)


def _check(request):
    tables = load_schema(request.path).tables
    columns = sum(len(table.columns) for table in tables)
    indexes = sum(len(table.indexes) for table in tables)
    return [f"ok, {len(tables)} tables, {columns} columns, {indexes} indexes"]


def _format(request):
    return format_schema(load_schema(request.path))


def _sql(request):
    changes = plan_changes(match_schemas(Schema(), load_schema(request.path)))
    return sql_lines(changes, request.dialect)


def _diff(request):
    matching = match_schemas(load_schema(request.old_path), load_schema(request.new_path))
    changes = plan_changes(matching.reversed() if request.down else matching)
    if request.format == "sql":
        return sql_lines(changes, request.dialect) or ["-- no changes"]
    return REPORTS[request.format](changes)


def _make(request):
    history = History(request.folder)
    old = history.schema()
    new = load_schema(request.path)
    matching = match_schemas(old, new)
    up = plan_changes(matching)
    report = text_lines(up)
    if request.dry_run or not up:
        return report
    down = plan_changes(matching.reversed())
    paths = history.add(
        request.title,
        request.dialect.name,
        up=sql_lines(up, request.dialect),
        down=sql_lines(down, request.dialect),
        change_count=len(up),
        schema=format_schema(new),
    )
    return report + [f"wrote {path}" for path in paths]


def _log(request):
    journal = History(request.folder).journal()
    return ["no migrations"] if journal is None else journal


_COMMANDS = {
    commandline.CheckRequest: _check,
    commandline.FormatRequest: _format,
    commandline.SqlRequest: _sql,
    commandline.DiffRequest: _diff,
    commandline.MakeRequest: _make,
    commandline.LogRequest: _log,
}
