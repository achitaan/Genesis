"""Check and test firewall policies. See cli.py for the commands."""

import sys

sys.dont_write_bytecode = True  # change no files but the one asked for

from cli import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
