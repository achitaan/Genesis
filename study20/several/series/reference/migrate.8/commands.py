"""The commands; each takes the parsed options and returns lines to print."""

import re

import risks
from changes import compare, find_renames
from dialects import DIALECTS
from docs import FORMATS
from errors import REFUSED, USAGE, Stop
from model import Schema
from reader import read_schema, standard_form
from reports import REPORTS, text
from store import Store


def _both_ways(old, new):
    renames = find_renames(old, new)
    return compare(old, new, renames), compare(new, old, renames.reversed())


def do_check(options):
    tables = read_schema(options.file).tables
    columns = sum(len(table.columns) for table in tables)
    indexes = sum(len(table.indexes) for table in tables)
    return [f"ok, {len(tables)} tables, {columns} columns, {indexes} indexes"]


def do_files(options):
    schema = read_schema(options.file)
    owners = [table.line.path for table in schema.tables]
    return [f"{path}: {owners.count(path)} tables" for path in schema.files]


def do_format(options):
    return standard_form(read_schema(options.file))


def do_docs(options):
    return FORMATS[options.format](read_schema(options.file))


def do_sql(options):
    up, _ = _both_ways(Schema(), read_schema(options.file))
    return DIALECTS[options.dialect].script(up)


def do_diff(options):
    old, new = read_schema(options.old), read_schema(options.new)
    up, down = _both_ways(old, new)
    return REPORTS[options.format](down if options.down else up, options.dialect)


def do_risks(options):
    up, down = _both_ways(read_schema(options.old), read_schema(options.new))
    return risks.FORMATS[options.format](risks.risks(down if options.down else up))


def _check_title(title):
    if not re.fullmatch(r"[a-z0-9_]+", title):
        raise Stop(USAGE)


def _count(raw, least):
    if not re.fullmatch(r"[1-9][0-9]{0,3}", raw) or int(raw) < least:
        raise Stop(USAGE)
    return int(raw)


def do_make(options):
    _check_title(options.title)
    store = Store(options.dir)
    old, new = store.schema(), read_schema(options.file)
    up, down = _both_ways(old, new)
    found = risks.risks(up)
    warnings = risks.text(found) if found else []
    if options.dry_run or not up:
        return text(up) + warnings
    if found and not options.accept:
        raise Stop(REFUSED, text(up) + warnings + ["not made, use --accept"])
    return _write_migration(options, store, up, down, old, new)


def _write_migration(options, store, up, down, old, new):
    dialect = DIALECTS[options.dialect]
    scripts = {"up": dialect.script(up), "down": dialect.script(down)}
    paths = store.add(options.title, options.dialect, len(up), scripts, old, new)
    return text(up) + [f"wrote {path}" for path in paths]


def do_undo(options):
    count, store = _count(options.count, 1), Store(options.dir)
    names = store.last(count)
    schema = store.before(names[0])
    store.remove(names)
    store.set_schema(schema)
    return [f"undid {name}" for name in reversed(names)]


def do_squash(options):
    count, store = _count(options.count, 2), Store(options.dir)
    _check_title(options.title)
    names = store.last(count)
    new, old = store.schema(), store.before(names[0])
    up, down = _both_ways(old, new)
    store.remove(names)
    return _write_migration(options, store, up, down, old, new) if up else text(up)


def do_log(options):
    return Store(options.dir).journal() or ["no migrations"]
