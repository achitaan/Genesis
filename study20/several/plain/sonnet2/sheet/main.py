"""Entry point: python3 sheet/main.py COMMAND ..."""
import sys

from spreadsheet.cli import main

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
