"""sheet: a spreadsheet kept in a text file."""

import sys

from commandline import parse_command_line
from commands import run
from errors import FileFormatError, UsageError


def main() -> int:
    try:
        result = run(parse_command_line(sys.argv[1:]))
    except UsageError as error:
        sys.stderr.write("sheet: " + error.message + "\n")
        return 2
    except FileFormatError as error:
        print(f"error {error.path}:{error.line}")
        return 3
    sys.stdout.write(result.output)
    return result.status


if __name__ == "__main__":
    sys.exit(main())
