"""The commands on the folder of migrations: make, undo, squash and log."""

from changes.compare import Comparison
from changes.matching import match_schemas
from changes.risks import find_risks
from commandline import Request
from errors import Refused
from history import History, migration_name
from output.changelist import changes_as_text
from output.risklist import risks_as_text
from schema.model import Schema
from schema.reader import read_schema
from sql.statements import changes_as_sql


def write_migration(
    history: History, title: str, dialect: str, old: Schema, new: Schema
) -> str:
    """Writes the migration from old to new, which differ."""
    matching = match_schemas(old, new)
    changes = Comparison(old, new, matching).changes()
    way_back = Comparison(new, old, matching.reversed()).changes()
    up = changes_as_sql(changes, dialect)
    down = changes_as_sql(way_back, dialect)
    return history.write_migration(title, dialect, up, down, old, len(changes))


def run_make(request: Request) -> str:
    history = History(request.folder)
    old = history.schema()
    new = read_schema(request.arguments[0])
    comparison = Comparison(old, new, match_schemas(old, new))
    changes = comparison.changes()
    report = changes_as_text(changes)
    risks = find_risks(comparison, changes)
    warning = risks_as_text(risks) if risks else ""
    if request.dry_run:
        return report + warning
    if not changes:
        return report
    if risks and not request.accept:
        raise Refused(report + warning + "not made, use --accept\n")
    written = write_migration(history, request.arguments[1], request.dialect, old, new)
    history.save_schema(new)
    return report + written


def check_count(history: History, number: int) -> list[str]:
    """The lines of the journal, which must be at least number."""
    lines = history.entries()
    if len(lines) < number:
        raise Refused(f"only {len(lines)} migrations\n")
    return lines


def oldest_before(history: History, lines: list[str], number: int) -> Schema:
    """The schema before the oldest of the last number migrations."""
    return history.schema_before(migration_name(lines[len(lines) - number]))


def run_undo(request: Request) -> str:
    history = History(request.folder)
    number = int(request.arguments[0]) if request.arguments else 1
    lines = check_count(history, number)
    before = oldest_before(history, lines, number)
    history.save_schema(before)
    return "".join([f"undid {name}\n" for name in history.take_back(number)])


def run_squash(request: Request) -> str:
    history = History(request.folder)
    number = int(request.arguments[0])
    lines = check_count(history, number)
    new = history.schema()
    old = oldest_before(history, lines, number)
    changes = Comparison(old, new, match_schemas(old, new)).changes()
    history.take_back(number)
    report = changes_as_text(changes)
    if not changes:
        return report
    title = request.arguments[1]
    return report + write_migration(history, title, request.dialect, old, new)


def run_log(request: Request) -> str:
    lines = History(request.folder).journal()
    if lines is None:
        return "no migrations\n"
    return "".join([line + "\n" for line in lines])
