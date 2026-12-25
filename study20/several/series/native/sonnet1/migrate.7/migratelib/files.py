"""Reading and writing files."""
import os

from migratelib.errors import Failure
from migratelib.reader import SchemaReader
from migratelib.reader import read_text
from migratelib.schema import Schema
from migratelib.validate import problems


def load_schema(path, may_be_missing=False):
    if may_be_missing and not os.path.exists(path):
        return Schema()
    content = read_text(path)
    if content is None:
        raise Failure(3, [path + ":0: cannot read"])
    reader = SchemaReader()
    reader.read_file(path, content)
    schema = reader.schema
    found = problems(schema)
    if len(found) > 0:
        raise Failure(3, [schema.where(place) + ": " + text for place, text in found])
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
