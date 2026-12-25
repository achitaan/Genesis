"""Reads a schema and reports its problems."""
from schema.checks import find_problems
from schema.model import Schema
from schema.reader import ReadProblem, SchemaReader


class BadSchema(Exception):
    """The message holds the lines to print."""


def load_schema(path: str) -> Schema:
    reader = SchemaReader()
    try:
        reader.read_first(path)
    except ReadProblem as problem:
        raise BadSchema(str(problem) + "\n")
    schema = reader.schema
    problems = find_problems(schema)
    if len(problems) > 0:
        raise BadSchema("".join([schema.files[found.file] + ":" + str(found.line) + ": "
                                 + found.text + "\n" for found in problems]))
    return schema
