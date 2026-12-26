"""Entry point of zonebook (see zonebook.txt)."""
import sys

from cli import main

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
