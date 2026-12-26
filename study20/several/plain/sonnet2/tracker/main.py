"""Entry point: python3 tracker/main.py COMMAND ..."""
import sys

from issues_app.cli import main

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
