"""Entry point of the kitchen program."""
import sys

from kitchenlib.cli import run


if __name__ == "__main__":
    sys.exit(run(sys.argv[1:]))
