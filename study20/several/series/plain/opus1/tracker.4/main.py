"""Entry point of the tracker program."""
import sys

from trackerlib.cli import run


if __name__ == "__main__":
    sys.exit(run(sys.argv[1:]))
