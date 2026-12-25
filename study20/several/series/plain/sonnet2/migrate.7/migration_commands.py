"""The commands on the folder of migrations: make, undo, squash and log."""

from changes.compare import Comparison
from changes.matching import match_schemas
from changes.risks import find_risks
from commandline import Request
from errors import Refused
from history import History, migration_name
from output.changelist import changes_as_text
from output.lines import join_lines
from output.risklist import risks_as_text
from schema.model import Schema
from schema.reader import read_schema
from sql.statements import changes_as_sql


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
        raise Refused(report + risks_as_text(risks) + "not made, use --accept\n")
    written = write_migration(history, request, old, new)
    history.set_schema(new)
    return report + written


def write_migration(history: History, request: Request, old: Schema, new: Schema) -> str:
    """Writes the migration from old to new; returns the lines `wrote ...`."""
    matching = match_schemas(old, new)
    changes = Comparison(old, new, matching).changes()
    way_back = Comparison(new, old, matching.reversed()).changes()
    paths = history.write_migration(
        request.title,
        request.dialect,
        old,
        changes_as_sql(changes, request.dialect),
        changes_as_sql(way_back, request.dialect),
        len(changes),
    )
    return join_lines(["wrote " + path for path in paths])


def last_migrations(history: History, count: int) -> list[str]:
    """The lines of the journal for the last migrations, the oldest first."""
    lines = history.journal() or []
    if len(lines) < count:
        raise Refused(f"only {len(lines)} migrations\n")
    return lines[-count:]


def run_undo(request: Request) -> str:
    history = History(request.folder)
    oldest = migration_name(last_migrations(history, request.count)[0])
    before = history.schema_before(oldest)
    history.set_schema(before)
    names = history.remove_last(request.count)
    return join_lines(["undid " + name for name in names])


def run_squash(request: Request) -> str:
    history = History(request.folder)
    oldest = migration_name(last_migrations(history, request.count)[0])
    new = history.schema()
    old = history.schema_before(oldest)
    changes = Comparison(old, new, match_schemas(old, new)).changes()
    history.remove_last(request.count)
    report = changes_as_text(changes)
    if not changes:
        return report
    return report + write_migration(history, request, old, new)


def run_log(request: Request) -> str:
    lines = History(request.folder).journal()
    if lines is None:
        return "no migrations\n"
    return join_lines(lines)
