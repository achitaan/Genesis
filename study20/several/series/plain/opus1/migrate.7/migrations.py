"""The commands that work on the folder of migrations."""

from changes.kinds import Change
from changes.planner import plan_changes, plan_way_back
from changes.reports import changes_as_text
from changes.risks import find_risks, risks_as_text
from errors import Refused
from journal import Journal, Migration
from output import print_lines
from schema.checker import load_schema
from schema.model import Schema
from schema.writer import format_schema
from sql.statements import changes_as_sql


def _write_migration(
    journal: Journal, title: str, dialect: str, old: Schema, new: Schema, changes: list[Change]
) -> None:
    """Writes the files of a migration from OLD to NEW and its line in the journal."""
    name = journal.next_name(title)
    way_back = plan_way_back(old, new)
    migration = Migration(
        name,
        f"{name} {dialect} {len(changes)}",
        [f"-- {name} up ({dialect})"] + changes_as_sql(changes, dialect),
        [f"-- {name} down ({dialect})"] + changes_as_sql(way_back, dialect),
        format_schema(old),
    )
    for path in journal.add(migration):
        print(f"wrote {path}")


def make(
    path: str, title: str, folder: str, dry_run: bool, accept: bool, dialect: str
) -> None:
    journal = Journal(folder)
    old = journal.load_schema()
    new = load_schema(path)
    changes = plan_changes(old, new)
    print_lines(changes_as_text(changes))
    if not changes:
        return
    found = find_risks(changes)
    if found and (dry_run or not accept):
        print_lines(risks_as_text(found))
    if dry_run:
        return
    if found and not accept:
        raise Refused("not made, use --accept")
    _write_migration(journal, title, dialect, old, new, changes)
    journal.write_schema(format_schema(new))


def log(folder: str) -> None:
    journal = Journal(folder)
    if journal.exists():
        print_lines(journal.entries())
    else:
        print("no migrations")


def undo(count: int, folder: str) -> None:
    journal = Journal(folder)
    names = journal.last_names(count)
    before = journal.load_schema_before(names[0])
    journal.write_schema(format_schema(before))
    journal.remove_last(count)
    for name in reversed(names):
        print(f"undid {name}")


def squash(count: int, title: str, folder: str, dialect: str) -> None:
    journal = Journal(folder)
    names = journal.last_names(count)
    new = journal.load_schema()
    old = journal.load_schema_before(names[0])
    changes = plan_changes(old, new)
    print_lines(changes_as_text(changes))
    journal.remove_last(count)
    if changes:
        _write_migration(journal, title, dialect, old, new, changes)
