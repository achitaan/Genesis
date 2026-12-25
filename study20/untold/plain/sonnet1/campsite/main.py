"""Entry point of the campsite booking office (see campsite.txt)."""
import sys

from cli import main

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
