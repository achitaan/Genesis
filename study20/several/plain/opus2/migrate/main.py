"""Entry point of migrate, database schemas and the SQL that changes them."""

import sys

from changes.plan import ImpossibleChange
from commandline import parse_command_line
from commands import run_command
from errors import SchemaProblems, UsageError
from textio import prepare_streams

USAGE, BAD_SCHEMA, IMPOSSIBLE = 2, 3, 4


def main(words):
    prepare_streams()
    try:
        run_command(parse_command_line(words))
    except UsageError as error:
        print(f"usage: {error}", file=sys.stderr)
        return USAGE
    except SchemaProblems as error:
        for line, text in error.problems:
            print(f"{error.path}:{line}: {text}")
        return BAD_SCHEMA
    except ImpossibleChange as error:
        print(error)
        return IMPOSSIBLE
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
