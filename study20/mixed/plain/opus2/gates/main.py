"""Check, tabulate and simulate digital circuits. See cli.py for the commands."""

import sys

sys.dont_write_bytecode = True  # leave no files behind beside the ones asked for

from cli import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
