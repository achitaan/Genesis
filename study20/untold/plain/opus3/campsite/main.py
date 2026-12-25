"""Booking office of a small campsite: python3 campsite/main.py COMMAND [WORD...]"""

import sys

sys.dont_write_bytecode = True      # leave no files behind, wherever the program is started

from bookings import read_bookings, write_bookings
from commands import is_skipped, parse_command, split_command_line
from office import Office, Refused
from site_description import SiteError, read_site
from words import BadForm

OK = 0
REFUSED = 1
USAGE_ERROR = 2
SITE_ERROR = 3


def main(words):
    try:
        if words[:1] == ["run"]:
            script = read_script(words[1:])
        else:
            command = parse_command(words)
    except BadForm:
        return USAGE_ERROR

    try:
        site = read_site()
    except SiteError as error:
        print(error)
        return SITE_ERROR
    office = Office(site, read_bookings())

    if words[0] == "run":
        status, changed = run(script, office)
    else:
        status, changed = carry_out(command, office)
    if status == OK and changed:
        write_bookings(office.bookings)
    return status


def read_script(words):
    """The lines of the FILE of a run."""
    if len(words) != 1:
        raise BadForm("run needs one file")
    try:
        with open(words[0], encoding="utf-8", errors="surrogateescape", newline="\n") as file:
            return file.read().split("\n")
    except (OSError, ValueError):
        raise BadForm(words[0]) from None


def carry_out(command, office, prefix=""):
    """Return the exit status and whether the bookings have to be written."""
    try:
        lines = command.carry_out(office)
    except Refused as refusal:
        print(f"{prefix}refused: {refusal}")
        return REFUSED, False
    print("\n".join(lines))
    return OK, command.changes_bookings


def run(script, office):
    changed = False
    for number, line in enumerate(script, 1):
        if is_skipped(line):
            continue
        prefix = f"line {number}: "
        try:
            command = parse_command(split_command_line(line))
        except BadForm:
            print(f"{prefix}not understood")
            return USAGE_ERROR, False
        status, has_changed = carry_out(command, office, prefix)
        if status != OK:
            return status, False
        changed = changed or has_changed
    return OK, changed


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="surrogateescape")
    sys.exit(main(sys.argv[1:]))
