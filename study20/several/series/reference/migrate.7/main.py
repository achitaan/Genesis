"""migrate - database schemas and the SQL that changes them."""

import argparse
import sys

import commands
import risks
from dialects import DIALECTS
from docs import FORMATS
from errors import USAGE, Stop
from reports import REPORTS

FILE = ("file", {})
DIALECT = ("--dialect", {"choices": list(DIALECTS), "default": "sqlite"})
DIR = ("--dir", {"default": "migrations"})

COMMANDS = {
    "check": (commands.do_check, [FILE]),
    "format": (commands.do_format, [FILE]),
    "files": (commands.do_files, [FILE]),
    "docs": (commands.do_docs, [
        FILE, ("--format", {"choices": list(FORMATS), "default": "markdown"})]),
    "sql": (commands.do_sql, [FILE, DIALECT]),
    "diff": (commands.do_diff, [
        ("old", {}), ("new", {}), DIALECT, ("--down", {"action": "store_true"}),
        ("--format", {"choices": list(REPORTS), "default": "text"})]),
    "make": (commands.do_make, [FILE, ("title", {}), DIR, DIALECT,
                                ("--dry-run", {"action": "store_true"}),
                                ("--accept", {"action": "store_true"})]),
    "risks": (commands.do_risks, [
        ("old", {}), ("new", {}), ("--down", {"action": "store_true"}),
        ("--format", {"choices": list(risks.FORMATS), "default": "text"})]),
    "undo": (commands.do_undo, [("count", {"nargs": "?", "default": "1"}), DIR]),
    "squash": (commands.do_squash, [("count", {}), ("title", {}), DIR, DIALECT]),
    "log": (commands.do_log, [DIR]),
}


def main(arguments):
    try:
        if not arguments or arguments[0] not in COMMANDS:
            raise Stop(USAGE)
        run, declared = COMMANDS[arguments[0]]
        parser = argparse.ArgumentParser(prog=f"migrate {arguments[0]}", allow_abbrev=False)
        for name, settings in declared:
            parser.add_argument(name, **settings)
        lines, status = run(parser.parse_intermixed_args(arguments[1:])), 0
    except Stop as stop:
        lines, status = stop.lines, stop.status
        if status == USAGE:
            print("usage: migrate COMMAND [ARGUMENT...] [OPTION...]", file=sys.stderr)
    for line in lines:
        print(line)
    return status


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
