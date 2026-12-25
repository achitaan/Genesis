"""Entry point: python3 kitchen/main.py COMMAND ..."""
import sys

from cookbook.cli import main

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
