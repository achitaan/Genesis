"""The commands that only read schema files."""

from changes.kinds import Change
from changes.planner import plan_changes, plan_way_back
from changes.reports import changes_as_json, changes_as_text
from changes.risks import find_risks, risks_as_json, risks_as_text
from docs import schema_as_json, schema_as_markdown
from output import print_lines
from schema.checker import load_schema
from schema.model import Schema
from schema.writer import format_schema
from sql.statements import changes_as_sql


def check(path: str) -> None:
    schema = load_schema(path)
    columns = sum([len(table.columns) for table in schema.tables])
    indexes = sum([len(table.indexes) for table in schema.tables])
    print(f"ok, {len(schema.tables)} tables, {columns} columns, {indexes} indexes")


def format_file(path: str) -> None:
    print_lines(format_schema(load_schema(path)))


def files(path: str) -> None:
    schema = load_schema(path)
    for number, name in enumerate(schema.files):
        print(f"{name}: {len(schema.tables_in_file(number))} tables")


def docs(path: str, form: str) -> None:
    schema = load_schema(path)
    print_lines(schema_as_json(schema) if form == "json" else schema_as_markdown(schema))


def sql(path: str, dialect: str) -> None:
    changes = plan_changes(Schema([], []), load_schema(path))
    print_lines(changes_as_sql(changes, dialect))


def _plan(old: Schema, new: Schema, down: bool) -> list[Change]:
    return plan_way_back(old, new) if down else plan_changes(old, new)


def diff(old_path: str, new_path: str, form: str, down: bool, dialect: str) -> None:
    old = load_schema(old_path)
    new = load_schema(new_path)
    changes = _plan(old, new, down)
    if form == "json":
        print_lines(changes_as_json(changes))
    elif form == "text":
        print_lines(changes_as_text(changes))
    elif changes:
        print_lines(changes_as_sql(changes, dialect))
    else:
        print("-- no changes")


def risks(old_path: str, new_path: str, form: str, down: bool) -> None:
    old = load_schema(old_path)
    new = load_schema(new_path)
    found = find_risks(_plan(old, new, down))
    print_lines(risks_as_json(found) if form == "json" else risks_as_text(found))
