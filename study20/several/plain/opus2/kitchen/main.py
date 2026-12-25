"""Entry point of kitchen: recipes, a pantry and shopping lists."""

import sys

from commandline import parse_command_line
from commands import run_command
from errors import FileFormError, UsageError
from files.textio import prepare_streams

USAGE, BAD_FILE = 2, 3


def main(words):
    prepare_streams()
    # Recipes may be nested deeply and numbers may be long.
    sys.setrecursionlimit(1_000_000)
    sys.set_int_max_str_digits(0)
    try:
        return run_command(parse_command_line(words))
    except UsageError as error:
        print(f"usage: {error}", file=sys.stderr)
        return USAGE
    except FileFormError as error:
        print(f"error {error.path}:{error.line}")
        return BAD_FILE


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
