"""Schema files: their contents, how they are read, checked and written."""

from errors import SchemaError
from schema.checker import find_problems
from schema.model import Schema
from schema.parser import SchemaSyntaxError, parse_schema
from textfiles import read_text


def read_schema(path, may_be_missing=False):
    """Returns the checked Schema of a file; raises SchemaError."""
    try:
        text = read_text(path)
    except FileNotFoundError:
        if may_be_missing:
            return Schema()
        raise SchemaError(path, [(0, "cannot read")]) from None
    except OSError:
        raise SchemaError(path, [(0, "cannot read")]) from None
    try:
        schema = parse_schema(text)
    except SchemaSyntaxError as error:
        raise SchemaError(path, [(error.line, "syntax error")]) from None
    problems = find_problems(schema)
    if problems:
        raise SchemaError(path, problems)
    return schema
