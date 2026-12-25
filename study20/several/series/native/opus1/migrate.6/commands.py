"""The commands of the program."""

from changes.kinds import Change
from changes.planner import plan_changes, plan_way_back
from changes.reports import changes_as_json, changes_as_text
from changes.risks import find_risks, risks_as_json, risks_as_text
from docs import schema_as_json, schema_as_markdown
from errors import NotAccepted
from journal import Journal
from schema.checker import load_schema
from schema.model import Schema
from schema.writer import format_schema
from sql.statements import changes_as_sql


def _print_lines(lines: list[str]) -> None:
    for line in lines:
        print(line)


def check(path: str) -> None:
    schema = load_schema(path)
    columns = sum([len(table.columns) for table in schema.tables])
    indexes = sum([len(table.indexes) for table in schema.tables])
    print(f"ok, {len(schema.tables)} tables, {columns} columns, {indexes} indexes")


def format_file(path: str) -> None:
    _print_lines(format_schema(load_schema(path)))


def files(path: str) -> None:
    schema = load_schema(path)
    for number, name in enumerate(schema.files):
        print(f"{name}: {len(schema.tables_in_file(number))} tables")


def docs(path: str, form: str) -> None:
    schema = load_schema(path)
    _print_lines(schema_as_json(schema) if form == "json" else schema_as_markdown(schema))


def sql(path: str, dialect: str) -> None:
    changes = plan_changes(Schema([], []), load_schema(path))
    _print_lines(changes_as_sql(changes, dialect))


def _plan(old: Schema, new: Schema, down: bool) -> list[Change]:
    return plan_way_back(old, new) if down else plan_changes(old, new)


def diff(old_path: str, new_path: str, form: str, down: bool, dialect: str) -> None:
    old = load_schema(old_path)
    new = load_schema(new_path)
    changes = _plan(old, new, down)
    if form == "json":
        _print_lines(changes_as_json(changes))
    elif form == "text":
        _print_lines(changes_as_text(changes))
    elif changes:
        _print_lines(changes_as_sql(changes, dialect))
    else:
        print("-- no changes")


def risks(old_path: str, new_path: str, form: str, down: bool) -> None:
    old = load_schema(old_path)
    new = load_schema(new_path)
    found = find_risks(_plan(old, new, down))
    _print_lines(risks_as_json(found) if form == "json" else risks_as_text(found))


def make(
    path: str, title: str, folder: str, dry_run: bool, is_accepted: bool, dialect: str
) -> None:
    journal = Journal(folder)
    old = journal.load_schema()
    new = load_schema(path)
    changes = plan_changes(old, new)
    _print_lines(changes_as_text(changes))
    found = find_risks(changes)
    if found and (dry_run or not is_accepted):
        _print_lines(risks_as_text(found))
    if dry_run or not changes:
        return
    if found and not is_accepted:
        raise NotAccepted("not made, use --accept")
    name = journal.next_name(title)
    up = [f"-- {name} up ({dialect})"] + changes_as_sql(changes, dialect)
    down = [f"-- {name} down ({dialect})"] + changes_as_sql(plan_way_back(old, new), dialect)
    journal.add(name, f"{name} {dialect} {len(changes)}", up, down, format_schema(new))
    print(f"wrote {journal.script_path(name, 'up')}")
    print(f"wrote {journal.script_path(name, 'down')}")


def log(folder: str) -> None:
    journal = Journal(folder)
    if journal.exists():
        _print_lines(journal.entries())
    else:
        print("no migrations")
