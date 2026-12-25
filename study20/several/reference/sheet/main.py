"""sheet - a spreadsheet in a text file."""

import argparse
import sys

import commands
from errors import USAGE, Stop
from views import VIEWS

FILE = ("file", {})
COMMANDS = {
    "calc": (commands.do_calc, [
        FILE, ("--range", {}), ("--out", {}), ("--formulas", {"action": "store_true"}),
        ("--format", {"choices": list(VIEWS), "default": "grid"})]),
    "get": (commands.do_get, [FILE, ("cells", {"nargs": "+"})]),
    "set": (commands.do_set, [FILE, ("changes", {"nargs": "+"})]),
    "copy": (commands.do_copy, [FILE, ("source", {}), ("target", {})]),
    "check": (commands.do_check, [FILE]),
}


def main(arguments):
    sys.setrecursionlimit(50000)
    try:
        if not arguments or arguments[0] not in COMMANDS:
            raise Stop(USAGE)
        run, declared = COMMANDS[arguments[0]]
        parser = argparse.ArgumentParser(prog=f"sheet {arguments[0]}", allow_abbrev=False)
        for name, settings in declared:
            parser.add_argument(name, **settings)
        lines, status = run(parser.parse_intermixed_args(arguments[1:])), 0
    except Stop as stop:
        lines, status = stop.lines, stop.status
        if status == USAGE:
            print("usage: sheet COMMAND FILE [ARGUMENT...] [OPTION...]", file=sys.stderr)
    for line in lines:
        print(line)
    return status


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
