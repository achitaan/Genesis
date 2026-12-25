"""CAMPSITE - the booking office of a small campsite.

python3 campsite/main.py COMMAND [WORD...]
"""

import sys

from bookings import load_bookings, save_bookings
from commands import Office, parse_command
from errors import Refused, SiteError, UsageError
from runfile import read_command_file, split_command
from siteplan import load_site

OK, REFUSED, USAGE, BAD_SITE = 0, 1, 2, 3


def show(lines):
    for line in lines:
        print(line)


def run_single(command, office):
    try:
        show(command(office))
    except Refused as refusal:
        print("refused: %s" % refusal)
        return REFUSED
    return OK


def run_file(lines, office):
    for number, line in lines:
        try:
            show(parse_command(split_command(line))(office))
        except Refused as refusal:
            print("line %d: refused: %s" % (number, refusal))
            return REFUSED
        except UsageError:
            print("line %d: not understood" % number)
            return USAGE
    return OK


def main(words):
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="surrogateescape", newline="\n")
    try:
        if words[:1] == ["run"]:
            if len(words) != 2:
                raise UsageError("run needs one FILE")
            work, carry_out = read_command_file(words[1]), run_file
        else:
            work, carry_out = parse_command(words), run_single
        office = Office(load_site(), load_bookings())
    except UsageError:
        return USAGE
    except SiteError as error:
        print(error)
        return BAD_SITE
    status = carry_out(work, office)
    if status == OK and office.changed:
        save_bookings(office.bookings)
    return status


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
