"""kitchen: recipes, a pantry and shopping lists."""

import sys

from commandline import parse_command_line
from commands import run
from errors import CommandError, FileFormatError, UsageError


def main() -> int:
    try:
        request = parse_command_line(sys.argv[1:])
        result = run(request)
    except UsageError as error:
        sys.stderr.write("kitchen: " + error.message + "\n")
        return 2
    except FileFormatError as error:
        print(f"error {error.path}:{error.line}")
        return 3
    except CommandError as error:
        print(error.message)
        return 4
    sys.stdout.write(result.output)
    return result.status


if __name__ == "__main__":
    sys.exit(main())
