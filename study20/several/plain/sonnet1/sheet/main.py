"""Entry point of the sheet program."""
import sys

from sheetlib.cli import main

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
