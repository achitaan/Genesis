"""Entry point of sheet, a spreadsheet kept in a text file."""

import sys

from commandline import parse_command_line
from commands import run_command
from errors import SheetFileError, UsageError
from textio import prepare_streams

OK, USAGE, BAD_FILE = 0, 2, 3


def main(words):
    prepare_streams()
    # Formulas may be nested deeply and numbers may be long.
    sys.setrecursionlimit(1_000_000)
    sys.set_int_max_str_digits(0)
    try:
        return run_command(parse_command_line(words))
    except UsageError as error:
        print(f"usage: {error}", file=sys.stderr)
        return USAGE
    except SheetFileError as error:
        print(f"error {error.path}:{error.line}")
        return BAD_FILE


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
