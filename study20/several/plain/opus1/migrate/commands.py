"""The commands. Each takes a Request and returns the lines to print."""

from dataclasses import dataclass

from changes.compare import find_changes
from changes.matching import Matching
from changes.reports import json_lines, text_lines
from history import History
from schema import read_schema
from schema.model import Schema
from schema.writer import schema_lines
from sql import sql_lines


@dataclass
class Request:
    """A command line whose values have been checked."""

    arguments: list
    dialect: str = "sqlite"
    format: str = "text"
    dir: str = "migrations"
    down: bool = False
    dry_run: bool = False


def check(request):
    schema = read_schema(*request.arguments)
    columns = sum(len(table.columns) for table in schema.tables)
    return [
        f"ok, {len(schema.tables)} tables, {columns} columns,"
        f" {len(schema.indexes())} indexes"
    ]


def format_schema(request):
    return schema_lines(read_schema(*request.arguments))


def sql(request):
    schema = read_schema(*request.arguments)
    return sql_lines(find_changes(Matching.of(Schema(), schema)), request.dialect)


def diff(request):
    old, new = [read_schema(path) for path in request.arguments]
    matching = Matching.of(old, new)
    changes = find_changes(matching.reversed() if request.down else matching)
    if request.format == "sql":
        return sql_lines(changes, request.dialect) or ["-- no changes"]
    if request.format == "json":
        return json_lines(changes)
    return text_lines(changes)


def make(request):
    path, title = request.arguments
    history = History(request.dir)
    old = history.read_schema()
    new = read_schema(path)
    matching = Matching.of(old, new)
    changes = find_changes(matching)
    lines = text_lines(changes)
    if request.dry_run or not changes:
        return lines
    way_back = find_changes(matching.reversed())
    paths = history.add(
        title,
        request.dialect,
        new,
        sql_lines(changes, request.dialect),
        sql_lines(way_back, request.dialect),
        len(changes),
    )
    return lines + [f"wrote {written}" for written in paths]


def log(request):
    lines = History(request.dir).journal_lines()
    return ["no migrations"] if lines is None else lines
