"""MIGRATE: database schemas and the SQL that changes them."""

import sys

from cli import run

if __name__ == "__main__":
    sys.exit(run(sys.argv[1:]))
