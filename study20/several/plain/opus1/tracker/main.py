"""Starts tracker: the open issues of a project in a folder of text files."""

import sys

from cli import main

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
