"""TRACKER: the open issues of a project in a folder of text files."""

import sys

from cli import run

if __name__ == "__main__":
    sys.exit(run(sys.argv[1:]))
