"""Carries out the commands; each returns what goes to stdout."""

from changes.change import Change
from changes.compare import Comparison
from changes.matching import match_schemas
from changes.risks import Risk, find_risks
from commandline import Request
from errors import NotAccepted
from history import History
from output.docs import docs_as_json, docs_as_markdown
from output.risklist import risks_as_json, risks_as_text
from output.changelist import changes_as_json, changes_as_text
from schema.model import Schema
from schema.reader import read_schema
from schema.writer import format_schema
from sql.statements import changes_as_sql


def run(request: Request) -> str:
    if request.command == "check":
        return run_check(request)
    if request.command == "files":
        return run_files(request)
    if request.command == "format":
        return format_schema(read_schema(request.arguments[0]))
    if request.command == "sql":
        return run_sql(request)
    if request.command == "docs":
        return run_docs(request)
    if request.command == "diff":
        return run_diff(request)
    if request.command == "risks":
        return run_risks(request)
    if request.command == "make":
        return run_make(request)
    return run_log(request)


def join_lines(lines: list[str]) -> str:
    return "".join([line + "\n" for line in lines])


def run_check(request: Request) -> str:
    tables = read_schema(request.arguments[0]).tables
    columns = sum([len(table.columns) for table in tables])
    indexes = sum([len(table.indexes) for table in tables])
    return f"ok, {len(tables)} tables, {columns} columns, {indexes} indexes\n"


def run_files(request: Request) -> str:
    schema = read_schema(request.arguments[0])
    lines: list[str] = []
    for number, name in enumerate(schema.files):
        count = len([table for table in schema.tables if table.file == number])
        lines.append(f"{name}: {count} tables")
    return join_lines(lines)


def run_docs(request: Request) -> str:
    schema = read_schema(request.arguments[0])
    if request.format == "json":
        return docs_as_json(schema)
    return docs_as_markdown(schema)


def run_sql(request: Request) -> str:
    old = Schema()
    new = read_schema(request.arguments[0])
    changes = Comparison(old, new, match_schemas(old, new)).changes()
    return join_lines(changes_as_sql(changes, request.dialect))


def compare_files(request: Request) -> tuple[list[Change], list[Risk]]:
    """The changes from OLD to NEW, or back with --down, and their risks."""
    old = read_schema(request.arguments[0])
    new = read_schema(request.arguments[1])
    matching = match_schemas(old, new)
    if request.down:
        old, new, matching = new, old, matching.reversed()
    changes = Comparison(old, new, matching).changes()
    return changes, find_risks(changes, old, matching)


def run_diff(request: Request) -> str:
    changes, _ = compare_files(request)
    if request.format == "json":
        return changes_as_json(changes)
    if request.format == "text":
        return changes_as_text(changes)
    if not changes:
        return "-- no changes\n"
    return join_lines(changes_as_sql(changes, request.dialect))


def run_risks(request: Request) -> str:
    _, risks = compare_files(request)
    if request.format == "json":
        return risks_as_json(risks)
    return risks_as_text(risks)


def run_make(request: Request) -> str:
    history = History(request.folder)
    old = history.schema()
    new = read_schema(request.arguments[0])
    matching = match_schemas(old, new)
    changes = Comparison(old, new, matching).changes()
    report = changes_as_text(changes)
    risks = find_risks(changes, old, matching)
    if request.dry_run or not changes:
        return report + (risks_as_text(risks) if risks else "")
    if risks and not request.accept:
        raise NotAccepted(report + risks_as_text(risks) + "not made, use --accept\n")
    way_back = Comparison(new, old, matching.reversed()).changes()
    dialect = request.dialect
    name = history.next_name(request.arguments[1])
    up = history.write_script(name, "up", dialect, changes_as_sql(changes, dialect))
    down = history.write_script(name, "down", dialect, changes_as_sql(way_back, dialect))
    history.record(new, f"{name} {dialect} {len(changes)}")
    return report + f"wrote {up}\nwrote {down}\n"


def run_log(request: Request) -> str:
    lines = History(request.folder).journal()
    if lines is None:
        return "no migrations\n"
    return join_lines(lines)
