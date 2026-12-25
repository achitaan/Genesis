"""Schema files: the model, reading, checking and writing them."""
from ..errors import BadSchema
from .check import find_problems
from .model import Schema
from .parse import BadLine, parse


def load(path, missing_is_empty=False):
    """Read and check a schema file; BadSchema lists what is wrong."""
    try:
        with open(path, encoding="utf-8", errors="surrogateescape") as stream:
            text = stream.read()
    except (OSError, ValueError) as failure:
        if missing_is_empty and isinstance(failure, FileNotFoundError):
            return Schema([])
        raise BadSchema(f"{path}:0: cannot read") from None
    try:
        schema = parse(text)
    except BadLine as failure:
        raise BadSchema(f"{path}:{failure.line}: syntax error") from None
    problems = find_problems(schema)
    if problems:
        raise BadSchema(*(f"{path}:{line}: {text}" for line, text in problems))
    return schema
