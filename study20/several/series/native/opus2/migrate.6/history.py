"""The folder of the migrations made so far."""
import os

from schema.loader import load_schema
from schema.model import Schema
from schema.reader import read_text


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


def record(folder: str, title: str, dialect: str, up: str, down: str,
           schema: str, count: int) -> list[str]:
    """Writes one migration; returns the paths of its two SQL files."""
    lines = journal_lines(folder)
    name = str(len(lines) + 1).rjust(4, "0") + "_" + title
    os.makedirs(folder, exist_ok=True)
    up_path = folder + "/" + name + ".up.sql"
    down_path = folder + "/" + name + ".down.sql"
    write_text(up_path, "-- " + name + " up (" + dialect + ")\n" + up)
    write_text(down_path, "-- " + name + " down (" + dialect + ")\n" + down)
    write_text(schema_path(folder), schema)
    lines.append(name + " " + dialect + " " + str(count))
    write_text(folder + "/journal.txt", "".join([line + "\n" for line in lines]))
    return [up_path, down_path]
