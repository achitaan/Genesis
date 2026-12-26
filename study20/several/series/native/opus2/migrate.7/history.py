"""The folder of the migrations made so far."""
import os

from schema.formatter import format_schema
from schema.loader import load_schema
from schema.model import Schema
from schema.reader import read_text


class TooFewMigrations(Exception):
    """The journal has not as many lines as wanted."""

    def __init__(self, found: int):
        super().__init__("only " + str(found) + " migrations")
        self.found = found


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


def save_schema(folder: str, schema: Schema) -> None:
    write_text(schema_path(folder), format_schema(schema))


def save_journal(folder: str, lines: list[str]) -> None:
    """Writes the journal; one without lines is no file."""
    path = folder + "/journal.txt"
    if len(lines) > 0:
        write_text(path, "".join([line + "\n" for line in lines]))
    elif os.path.exists(path):
        os.remove(path)


def before_path(folder: str, name: str) -> str:
    return folder + "/" + name + ".before.txt"


def migration_files(folder: str, name: str) -> list[str]:
    start = folder + "/" + name
    return [start + ".up.sql", start + ".down.sql", before_path(folder, name)]


def record(folder: str, title: str, dialect: str, up: str, down: str,
           before: Schema, count: int) -> list[str]:
    """Writes one migration and its line; returns the paths of its files."""
    lines = journal_lines(folder)
    name = str(len(lines) + 1).rjust(4, "0") + "_" + title
    os.makedirs(folder, exist_ok=True)
    paths = migration_files(folder, name)
    write_text(paths[0], "-- " + name + " up (" + dialect + ")\n" + up)
    write_text(paths[1], "-- " + name + " down (" + dialect + ")\n" + down)
    write_text(paths[2], format_schema(before))
    lines.append(name + " " + dialect + " " + str(count))
    save_journal(folder, lines)
    return paths


def last_migrations(folder: str, count: int) -> list[str]:
    """The names of the last migrations, the oldest first."""
    lines = journal_lines(folder)
    if len(lines) < count:
        raise TooFewMigrations(len(lines))
    return [line.split(" ")[0] for line in lines[len(lines) - count:]]


def remove_last(folder: str, names: list[str]) -> None:
    """Takes the last migrations, which have these names, out of the folder."""
    lines = journal_lines(folder)
    save_journal(folder, lines[:len(lines) - len(names)])
    for name in names:
        for path in migration_files(folder, name):
            if os.path.exists(path):
                os.remove(path)
