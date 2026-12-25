"""Reads a schema file and reports its problems."""
from schema.checks import find_problems
from schema.model import Schema
from schema.parser import SchemaSyntaxError, parse_schema


class BadSchema(Exception):
    """The message holds the lines to print."""


def read_text(path: str) -> str:
    with open(path, "r", encoding="utf-8") as handle:
        return handle.read()


def load_schema(path: str) -> Schema:
    try:
        text = read_text(path)
    except OSError:
        raise BadSchema(path + ":0: cannot read\n")
    except UnicodeDecodeError:
        raise BadSchema(path + ":0: cannot read\n")
    try:
        schema = parse_schema(text)
    except SchemaSyntaxError as problem:
        raise BadSchema(path + ":" + str(problem.line) + ": syntax error\n")
    problems = find_problems(schema)
    if len(problems) > 0:
        raise BadSchema("".join([path + ":" + str(found.line) + ": " + found.text + "\n"
                                 for found in problems]))
    return schema
