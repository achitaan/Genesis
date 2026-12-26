"""Look after the name server zones of a small network: python3 zonebook/main.py COMMAND ..."""
import sys

from cli import main

if __name__ == "__main__":
    sys.stdout.reconfigure(errors="surrogateescape")
    sys.exit(main(sys.argv[1:]))
