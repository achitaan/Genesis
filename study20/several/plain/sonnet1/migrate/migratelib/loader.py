"""Reading and checking a schema file."""
from .errors import SchemaError
from .model import Schema
from .parser import SyntaxProblem, parse
from .validate import problems


def load(path, missing_ok=False):
    try:
        with open(path, "rb") as handle:
            text = handle.read().decode("utf-8")
    except FileNotFoundError:
        if missing_ok:
            return Schema()
        raise SchemaError("%s:0: cannot read" % path)
    except (OSError, UnicodeDecodeError):
        raise SchemaError("%s:0: cannot read" % path)
    try:
        schema = parse(text)
    except SyntaxProblem as problem:
        raise SchemaError("%s:%d: syntax error" % (path, problem.line))
    found = problems(schema)
    if found:
        raise SchemaError(
            "\n".join("%s:%d: %s" % (path, line, text)
                      for line, text in found))
    return schema
