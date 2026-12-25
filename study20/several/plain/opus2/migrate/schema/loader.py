"""Loading schema files."""

from errors import SchemaProblems
from schema.checker import find_problems
from schema.parser import SchemaSyntaxError, parse_schema
from textio import read_text


def load_schema(path):
    """The schema in a file; SchemaProblems if there is anything wrong with it."""
    try:
        schema = parse_schema(read_text(path))
    except OSError:
        raise SchemaProblems(path, [(0, "cannot read")]) from None
    except SchemaSyntaxError as error:
        raise SchemaProblems(path, [(error.line, "syntax error")]) from None
    problems = find_problems(schema)
    if problems:
        raise SchemaProblems(path, problems)
    return schema
