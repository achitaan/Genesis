"""Starts migrate: database schemas and the SQL that changes them."""

import sys

from cli import main

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
