"""The commands. They return the text for stdout."""
from . import report, schema
from .changes import list_changes
from .journal import Folder
from .renames import Comparison
from .schema.write import standard_form
from .sql import DIALECTS, script


def _sql_lines(comparison, dialect):
    return script(list_changes(comparison), comparison, DIALECTS[dialect])


def _sql_text(lines):
    return "".join(line + "\n" for line in lines or ["-- no changes"])


def check(arguments, options):
    loaded = schema.load(arguments[0])
    columns = sum(len(table.columns) for table in loaded.tables)
    return (f"ok, {len(loaded.tables)} tables, {columns} columns, "
            f"{len(loaded.indexes())} indexes\n")


def format_schema(arguments, options):
    return standard_form(schema.load(arguments[0]))


def sql(arguments, options):
    comparison = Comparison.between(schema.Schema([]), schema.load(arguments[0]))
    return _sql_text(_sql_lines(comparison, options.get("--dialect", "sqlite")))


def diff(arguments, options):
    old = schema.load(arguments[0])
    new = schema.load(arguments[1])
    comparison = Comparison.between(old, new)
    if "--down" in options:
        comparison = comparison.reversed()
    changes = list_changes(comparison)
    output_format = options.get("--format", "text")
    if output_format == "json":
        return report.as_json(changes)
    if output_format == "sql":
        dialect = DIALECTS[options.get("--dialect", "sqlite")]
        return _sql_text(script(changes, comparison, dialect))
    return report.as_text(changes)


def make(arguments, options):
    path, title = arguments
    folder = Folder(options.get("--dir", "migrations"))
    old = schema.load(folder.schema_path, missing_is_empty=True)
    new = schema.load(path)
    comparison = Comparison.between(old, new)
    changes = list_changes(comparison)
    output = report.as_text(changes)
    if changes and "--dry-run" not in options:
        dialect = options.get("--dialect", "sqlite")
        written = folder.record(
            title, dialect, len(changes),
            up=script(changes, comparison, DIALECTS[dialect]),
            down=_sql_lines(comparison.reversed(), dialect),
            schema_text=standard_form(new))
        output += "".join(f"wrote {name}\n" for name in written)
    return output


def log(arguments, options):
    entries = Folder(options.get("--dir", "migrations")).entries()
    if entries is None:
        return "no migrations\n"
    return "".join(entry + "\n" for entry in entries)
