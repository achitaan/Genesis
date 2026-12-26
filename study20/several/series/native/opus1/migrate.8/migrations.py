"""The commands that work on the folder with the migrations."""

from changes.kinds import Change
from changes.planner import plan_changes, plan_way_back
from changes.reports import changes_as_text
from changes.risks import find_risks, risks_as_text
from errors import NotPossible
from journal import Journal
from output import print_lines
from schema.checker import load_schema
from schema.model import Schema
from schema.writer import format_schema
from sql.statements import changes_as_sql


def _write_migration(
    journal: Journal, title: str, old: Schema, new: Schema, changes: list[Change], dialect: str
) -> None:
    """Adds the changes from the old to the new schema as the next migration."""
    name = journal.next_name(title)
    up = [f"-- {name} up ({dialect})"] + changes_as_sql(changes, dialect)
    down = [f"-- {name} down ({dialect})"] + changes_as_sql(plan_way_back(old, new), dialect)
    paths = journal.add(name, f"{name} {dialect} {len(changes)}", up, down, format_schema(old))
    print_lines([f"wrote {path}" for path in paths])


def make(
    path: str, title: str, folder: str, dry_run: bool, is_accepted: bool, dialect: str
) -> None:
    journal = Journal(folder)
    old = journal.load_schema()
    new = load_schema(path)
    changes = plan_changes(old, new)
    print_lines(changes_as_text(changes))
    found = find_risks(changes)
    if found and (dry_run or not is_accepted):
        print_lines(risks_as_text(found))
    if dry_run or not changes:
        return
    if found and not is_accepted:
        raise NotPossible("not made, use --accept")
    _write_migration(journal, title, old, new, changes, dialect)
    journal.write_schema(format_schema(new))


def undo(count: int, folder: str) -> None:
    """Takes back the last migrations."""
    journal = Journal(folder)
    names = journal.last_names(count)
    before = journal.load_schema_before(names[0])
    journal.remove_last(count)
    journal.write_schema(format_schema(before))
    for name in reversed(names):
        print(f"undid {name}")


def squash(count: int, title: str, folder: str, dialect: str) -> None:
    """Makes a single migration out of the last ones."""
    journal = Journal(folder)
    names = journal.last_names(count)
    new = journal.load_schema()
    old = journal.load_schema_before(names[0])
    changes = plan_changes(old, new)
    print_lines(changes_as_text(changes))
    journal.remove_last(count)
    if changes:
        _write_migration(journal, title, old, new, changes, dialect)


def log(folder: str) -> None:
    journal = Journal(folder)
    if journal.exists():
        print_lines(journal.entries())
    else:
        print("no migrations")
