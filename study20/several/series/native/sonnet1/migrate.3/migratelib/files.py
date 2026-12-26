"""Reading and writing files."""
import os

from migratelib.errors import Failure
from migratelib.parser import LineError
from migratelib.parser import parse_schema
from migratelib.schema import Schema
from migratelib.validate import problems


def read_text(path):
    """The content of a file, or None if it cannot be read."""
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as handle:
            return handle.read()
    except OSError:
        return None


def load_schema(path, may_be_missing=False):
    if may_be_missing and not os.path.exists(path):
        return Schema()
    content = read_text(path)
    if content is None:
        raise Failure(3, [path + ":0: cannot read"])
    try:
        schema = parse_schema(content)
    except LineError as error:
        raise Failure(3, [path + ":" + str(error.line) + ": syntax error"])
    found = problems(schema)
    if len(found) > 0:
        raise Failure(3, [path + ":" + str(line) + ": " + text for line, text in found])
    return schema


def make_folder(path):
    try:
        os.makedirs(path, exist_ok=True)
    except OSError:
        raise Failure(4, ["cannot write " + path])


def write_lines(path, lines):
    try:
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("".join([line + "\n" for line in lines]))
    except OSError:
        raise Failure(4, ["cannot write " + path])
