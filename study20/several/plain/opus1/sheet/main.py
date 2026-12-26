"""Starts sheet: a spreadsheet kept in a text file."""

import sys

from cli import main

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
