"""The commands that work with the folder of migrations."""
from changes.compare import Comparison, compare
from changes.report import text_report
from cli import Request
from history import (
    before_path,
    current_schema,
    has_journal,
    journal_lines,
    last_migrations,
    record,
    remove_last,
    save_schema,
)
from output import emit
from risks.find import find_risks
from risks.report import text_risks
from schema.loader import load_schema
from sql.statements import comparison_sql


def make(request: Request) -> int:
    path = request.arguments[0]
    title = request.arguments[1]
    old = current_schema(request.folder)
    new = load_schema(path)
    comparison = compare(old, new)
    changes = comparison.changes
    found = find_risks(comparison)
    if len(changes) == 0 or request.dry_run:
        emit(text_report(changes))
        if len(found) > 0:
            emit(text_risks(found))
        return 0
    if len(found) > 0 and not request.accept:
        emit(text_report(changes) + text_risks(found) + "not made, use --accept\n")
        return 4
    written = write_migration(comparison, title, request)
    save_schema(request.folder, new)
    emit(text_report(changes) + written)
    return 0


def write_migration(comparison: Comparison, title: str, request: Request) -> str:
    """Writes the files of a migration; returns the lines that say so."""
    up = comparison_sql(comparison, request.dialect)
    down = comparison_sql(comparison.reversed(), request.dialect)
    paths = record(request.folder, title, request.dialect, up, down,
                   comparison.old, len(comparison.changes))
    return "".join(["wrote " + path + "\n" for path in paths])


def undo(folder: str, count: int) -> int:
    names = last_migrations(folder, count)
    before = load_schema(before_path(folder, names[0]))
    save_schema(folder, before)
    remove_last(folder, names)
    for name in reversed(names):
        emit("undid " + name + "\n")
    return 0


def squash(request: Request) -> int:
    folder = request.folder
    names = last_migrations(folder, int(request.arguments[0]))
    current = current_schema(folder)
    comparison = compare(load_schema(before_path(folder, names[0])), current)
    remove_last(folder, names)
    text = text_report(comparison.changes)
    if len(comparison.changes) > 0:
        text += write_migration(comparison, request.arguments[1], request)
    emit(text)
    return 0


def log(folder: str) -> int:
    if not has_journal(folder):
        emit("no migrations\n")
        return 0
    for line in journal_lines(folder):
        emit(line + "\n")
    return 0
