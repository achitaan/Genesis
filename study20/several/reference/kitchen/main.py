"""kitchen - recipes, pantry and shopping lists."""

import argparse
import sys

import commands
from errors import USAGE, Stop
from reports import REPORTS

BOOK = ("--book", {"default": "recipes.txt"})
PANTRY = ("--pantry", {"default": "pantry.txt"})
FORMAT = ("--format", {"choices": list(REPORTS), "default": "text"})
RECIPES = ("recipes", {"nargs": "+"})

COMMANDS = {
    "list": (commands.do_list, [BOOK, ("--tag", {})]),
    "show": (commands.do_show, [("recipe", {}), BOOK, FORMAT]),
    "shop": (commands.do_shop, [RECIPES, BOOK, PANTRY, FORMAT, ("--aisles", {}), ("--out", {}),
                                ("--all", {"action": "store_true"})]),
    "cook": (commands.do_cook, [RECIPES, BOOK, PANTRY]),
    "ready": (commands.do_ready, [BOOK, PANTRY]),
    "add": (commands.do_add, [("amount", {}), ("item", {}), PANTRY]),
    "pantry": (commands.do_pantry, [PANTRY, FORMAT]),
    "check": (commands.do_check, [BOOK]),
}


def main(arguments):
    try:
        if not arguments or arguments[0] not in COMMANDS:
            raise Stop(USAGE)
        run, declared = COMMANDS[arguments[0]]
        parser = argparse.ArgumentParser(prog=f"kitchen {arguments[0]}", allow_abbrev=False)
        for name, settings in declared:
            parser.add_argument(name, **settings)
        lines, status = run(parser.parse_intermixed_args(arguments[1:])), 0
    except Stop as stop:
        lines, status = stop.lines, stop.status
        if status == USAGE:
            print("usage: kitchen COMMAND [ARGUMENT...] [OPTION...]", file=sys.stderr)
    for line in lines:
        print(line)
    return status


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
