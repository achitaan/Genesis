"""Entry point of the migrate program."""
import sys

from migratelib.cli import main

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
