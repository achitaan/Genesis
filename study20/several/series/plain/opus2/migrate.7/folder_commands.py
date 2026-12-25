"""The commands that work with the folder of migrations."""
from changes.change import Change
from changes.compare import compare
from changes.matching import match_schemas
from changes.report import text_report
from changes.risks import find_risks, text_risks
from cli import Request
from history import (
    before_path,
    current_schema,
    forget_last,
    has_journal,
    journal_lines,
    migration_names,
    record,
    write_schema,
)
from output import emit
from schema.loader import load_schema
from schema.model import Schema
from sql.statements import sql_text


def make(request: Request) -> int:
    old = current_schema(request.folder)
    new = load_schema(request.arguments[0])
    matching = match_schemas(old, new)
    changes = compare(old, new, matching)
    risks = find_risks(old, changes, matching)
    if request.dry_run or len(changes) == 0:
        emit(text_report(changes) + (text_risks(risks) if len(risks) > 0 else ""))
        return 0
    if len(risks) > 0 and not request.accept:
        emit(text_report(changes) + text_risks(risks) + "not made, use --accept\n")
        return 4
    paths = write_migration(request, old, new, changes)
    write_schema(request.folder, new)
    emit(text_report(changes) + wrote_lines(paths))
    return 0


def wrote_lines(paths: list[str]) -> str:
    return "".join(["wrote " + path + "\n" for path in paths])


def write_migration(request: Request, old: Schema, new: Schema,
                    changes: list[Change]) -> list[str]:
    """Records the changes and the way back; returns the paths of the files."""
    backwards = compare(new, old, match_schemas(old, new).reversed())
    up = sql_text(changes, request.dialect, old.index_identities())
    down = sql_text(backwards, request.dialect, new.index_identities())
    title = request.arguments[1]
    return record(request.folder, title, request.dialect, up, down, old, len(changes))


def has_migrations(folder: str, count: int) -> bool:
    """Whether there are so many migrations; if not, says how many there are."""
    present = len(journal_lines(folder))
    if present < count:
        emit("only " + str(present) + " migrations\n")
    return present >= count


def schema_before(folder: str, count: int) -> Schema:
    """The schema before the last migrations, so many of them."""
    return load_schema(before_path(folder, migration_names(folder)[-count]))


def undo(folder: str, count: int) -> int:
    if not has_migrations(folder, count):
        return 4
    before = schema_before(folder, count)
    undone = migration_names(folder)[-count:]
    write_schema(folder, before)
    forget_last(folder, count)
    for name in reversed(undone):
        emit("undid " + name + "\n")
    return 0


def squash(request: Request) -> int:
    folder = request.folder
    if not has_migrations(folder, request.count):
        return 4
    new = current_schema(folder)
    old = schema_before(folder, request.count)
    changes = compare(old, new, match_schemas(old, new))
    forget_last(folder, request.count)
    paths = write_migration(request, old, new, changes) if len(changes) > 0 else []
    emit(text_report(changes) + wrote_lines(paths))
    return 0


def log(folder: str) -> int:
    if not has_journal(folder):
        emit("no migrations\n")
        return 0
    for line in journal_lines(folder):
        emit(line + "\n")
    return 0
