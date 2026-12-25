"""migrate: database schemas and the SQL that changes them."""

import sys

from commandline import parse_command_line
from commands import run
from errors import NotAccepted, SchemaError, UsageError


def main() -> int:
    try:
        output = run(parse_command_line(sys.argv[1:]))
    except UsageError as error:
        sys.stderr.write("migrate: " + error.message + "\n")
        return 2
    except SchemaError as error:
        sys.stdout.write("".join([problem + "\n" for problem in error.problems]))
        return 3
    except NotAccepted as error:
        sys.stdout.write(error.output)
        return 4
    sys.stdout.write(output)
    return 0


if __name__ == "__main__":
    sys.exit(main())
