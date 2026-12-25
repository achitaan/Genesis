"""Entry point of the migrate program."""
import sys

from migratelib.cli import run


if __name__ == "__main__":
    sys.exit(run(sys.argv[1:]))
