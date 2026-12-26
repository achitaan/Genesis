"""SHEET: a spreadsheet kept in a text file."""

import sys

from cli import run

if __name__ == "__main__":
    sys.exit(run(sys.argv[1:]))
