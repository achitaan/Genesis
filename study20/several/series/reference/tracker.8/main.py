"""tracker - issues of a project in a folder of text files."""

import argparse
import shlex
import sys

import commands
import fields
import history
import hours
import reports
import values
from errors import USAGE, Stop
from query import parse_query, parse_sort
from storage import Store

WHO = [("--by", {"type": values.name, "required": True}),
       ("--on", {"type": values.day, "required": True})]
ID = ("id", {"type": values.number})
IDS = ("ids", {"type": values.ranges})
QUERY = ("query", {"type": parse_query, "nargs": "?"})
PERIOD = [("--from", {"type": values.day, "dest": "first"}),
          ("--to", {"type": values.day, "dest": "end"})]
ALL = ("--all", {"action": "store_true"})
LABELS = {"type": values.labels, "default": []}


def one_of(names, default):
    return {"choices": list(names), "default": default}


COMMANDS = {
    "init": (commands.do_init, [("name", {"type": values.text}),
                                ("--people", {"type": values.names, "required": True}),
                                ("--labels", {"type": values.names, "default": []})]),
    "field": (commands.do_field, [("name", {"type": fields.field_name}),
                                  ("kind", {"type": fields.kind})]),
    "steps": (commands.do_steps, [("steps", {"type": values.steps})]),
    "new": (commands.do_new, [("title", {"type": values.text}),
                              ("own", {"type": commands.own_value, "nargs": "*"}), *WHO,
                              ("--priority", {"type": values.priority, "default": 3}),
                              ("--owner", {"type": values.name}),
                              ("--due", {"type": values.day}),
                              ("--labels", LABELS)]),
    "set": (commands.do_set, [IDS, ("changes", {"type": commands.change, "nargs": "+"}), *WHO]),
    "say": (commands.do_say, [IDS, ("text", {"type": values.text}), *WHO]),
    "work": (commands.do_work, [ID, ("time", {"type": values.minutes}),
                                ("text", {"type": values.text, "nargs": "?"}), *WHO]),
    "hours": (commands.do_hours, [QUERY, ALL, ("--by", one_of(hours.GROUPINGS, "person")), *PERIOD,
                                  ("--format", one_of(hours.FORMATS, "table"))]),
    "archive": (commands.do_archive, [("--before", {"type": values.day, "required": True}),
                                      ("--dry-run", {"action": "store_true"})]),
    "restore": (commands.do_restore, [IDS]),
    "show": (commands.do_show, [ID, ("--format", one_of(reports.ISSUE_FORMATS, "text"))]),
    "list": (commands.do_list, [QUERY, ALL, ("--sort", {"type": parse_sort, "default": "id"}),
                                ("--format", one_of(reports.LIST_FORMATS, "table"))]),
    "agenda": (commands.do_agenda, [QUERY, ("--on", {"type": values.day, "required": True})]),
    "history": (commands.do_history, [
        QUERY, ALL, ("--person", {"type": values.name}), *PERIOD,
        ("--last", {"type": values.number}), ("--format", one_of(history.FORMATS, "text"))]),
    "board": (commands.do_board, [QUERY, ALL, ("--by", {"type": reports.grouping_name, "default": "status"})]),
}


def run(arguments, store=None):
    """Run one command, print its lines and return the exit status."""
    try:
        if not arguments or arguments[0] not in COMMANDS:
            raise Stop(USAGE)
        command, declared = COMMANDS[arguments[0]]
        parser = argparse.ArgumentParser(prog=f"tracker {arguments[0]}", allow_abbrev=False)
        for name, settings in declared:
            parser.add_argument(name, **settings)
        if store is None:
            parser.add_argument("--store", default="issues")
        options = parser.parse_intermixed_args(arguments[1:])
        lines, status = command(options, store or Store(options.store)), 0
    except SystemExit:
        return USAGE
    except ValueError:
        lines, status = [], USAGE
    except Stop as stop:
        lines, status = stop.lines, stop.status
    for line in lines:
        print(line)
    return status


def run_batch(arguments):
    """Run the commands on stdin, line by line, up to the first that fails."""
    parser = argparse.ArgumentParser(prog="tracker batch", allow_abbrev=False)
    parser.add_argument("--store", default="issues")
    store = Store(parser.parse_args(arguments).store)
    for number, line in enumerate(sys.stdin.read().split("\n"), 1):
        if not line.strip() or line.strip().startswith("#"):
            continue
        try:
            status = run(shlex.split(line), store)
        except ValueError:
            status = USAGE
        if status:
            print(f"stopped at line {number}")
            return status
    return 0


def main(arguments):
    return run_batch(arguments[1:]) if arguments[:1] == ["batch"] else run(arguments)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
