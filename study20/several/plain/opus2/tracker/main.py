"""Entry point of tracker, the open issues of a project in a folder of text files."""

import sys

from application import run_command_line
from textio import prepare_streams


def main(words):
    prepare_streams()
    # Queries may be nested deeply.
    sys.setrecursionlimit(1_000_000)
    return run_command_line(words)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
