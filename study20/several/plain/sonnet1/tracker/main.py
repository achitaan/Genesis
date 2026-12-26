"""Entry point of the tracker program."""
import sys

from trackerlib.cli import main

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
