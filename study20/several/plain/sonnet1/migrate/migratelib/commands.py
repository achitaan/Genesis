"""The commands; each returns what goes to stdout."""
from .changes import changes
from .dialects import DIALECTS
from .loader import load
from .matching import match
from .model import Schema
from .report import as_json, as_text
from .sql import as_sql
from .standard import standard_form
from .store import Store


def check(request):
    schema = load(request.arguments[0])
    return "ok, %d tables, %d columns, %d indexes\n" % (
        len(schema.tables), sum(len(t.columns) for t in schema.tables),
        len(schema.indexes()))


def format_schema(request):
    return standard_form(load(request.arguments[0]))


def sql(request):
    empty, schema = Schema(), load(request.arguments[0])
    return as_sql(changes(empty, schema, match(empty, schema)),
                  DIALECTS[request.dialect])


def diff(request):
    old, new = (load(path) for path in request.arguments)
    matching = match(old, new)
    if "down" in request.options:
        old, new, matching = new, old, matching.inverted()
    found = changes(old, new, matching)
    if request.format == "json":
        return as_json(found)
    if request.format == "sql":
        return as_sql(found, DIALECTS[request.dialect]) if found \
            else "-- no changes\n"
    return as_text(found)


def make(request):
    path, title = request.arguments
    store = Store(request.folder)
    old = load(store.schema_path, missing_ok=True)
    new = load(path)
    matching = match(old, new)
    up = changes(old, new, matching)
    output = as_text(up)
    if "dry-run" in request.options or not up:
        return output
    down = changes(new, old, matching.inverted())
    stem = "%04d_%s" % (len(store.journal() or []) + 1, title)
    dialect = DIALECTS[request.dialect]
    for direction, found in (("up", up), ("down", down)):
        name = "%s.%s.sql" % (stem, direction)
        header = "-- %s %s (%s)\n" % (stem, direction, dialect.name)
        store.write(name, header + as_sql(found, dialect))
        output += "wrote %s\n" % store.path(name)
    store.write("schema.txt", standard_form(new))
    store.record("%s %s %d" % (stem, dialect.name, len(up)))
    return output


def log(request):
    lines = Store(request.folder).journal()
    if lines is None:
        return "no migrations\n"
    return "".join(line + "\n" for line in lines)


COMMANDS = {"check": check, "format": format_schema, "sql": sql,
            "diff": diff, "make": make, "log": log}
