"""The folder of the migrations made so far."""
import os

from schema.formatter import format_schema
from schema.loader import load_schema, read_text
from schema.model import Schema


def schema_path(folder: str) -> str:
    return folder + "/schema.txt"


def current_schema(folder: str) -> Schema:
    if not os.path.exists(schema_path(folder)):
        return Schema()
    return load_schema(schema_path(folder))


def journal_lines(folder: str) -> list[str]:
    path = folder + "/journal.txt"
    if not os.path.exists(path):
        return []
    lines = read_text(path).split("\n")
    if lines[-1] == "":
        lines.pop()
    return lines


def has_journal(folder: str) -> bool:
    return os.path.exists(folder + "/journal.txt")


def write_text(path: str, text: str) -> None:
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)


def migration_names(folder: str) -> list[str]:
    """The NNNN_TITLE of each migration, the oldest first."""
    return [line.split(" ")[0] for line in journal_lines(folder)]


def before_path(folder: str, name: str) -> str:
    return folder + "/" + name + ".before.txt"


def migration_files(folder: str, name: str) -> list[str]:
    start = folder + "/" + name
    return [start + ".up.sql", start + ".down.sql", before_path(folder, name)]


def write_schema(folder: str, schema: Schema) -> None:
    write_text(schema_path(folder), format_schema(schema))


def write_journal(folder: str, lines: list[str]) -> None:
    """Writes the journal; without lines there is none."""
    path = folder + "/journal.txt"
    if len(lines) > 0:
        write_text(path, "".join([line + "\n" for line in lines]))
    elif os.path.exists(path):
        os.remove(path)


def record(folder: str, title: str, dialect: str, up: str, down: str,
           before: Schema, count: int) -> list[str]:
    """Writes one migration; returns the paths of its files."""
    lines = journal_lines(folder)
    name = str(len(lines) + 1).rjust(4, "0") + "_" + title
    os.makedirs(folder, exist_ok=True)
    paths = migration_files(folder, name)
    write_text(paths[0], "-- " + name + " up (" + dialect + ")\n" + up)
    write_text(paths[1], "-- " + name + " down (" + dialect + ")\n" + down)
    write_text(paths[2], format_schema(before))
    write_journal(folder, lines + [name + " " + dialect + " " + str(count)])
    return paths


def forget_last(folder: str, count: int) -> None:
    """Takes the last migrations out of the journal and deletes their files."""
    lines = journal_lines(folder)
    for name in migration_names(folder)[-count:]:
        for path in migration_files(folder, name):
            if os.path.exists(path):
                os.remove(path)
    write_journal(folder, lines[:-count])
