#!/usr/bin/env python3
"""campsite: the booking office of a small campsite (see campsite.txt)."""
import sys

import bookings
import commands
import script
import sitefile
from errors import Refused, SiteError, UsageError


def run_script(lines, site, all_bookings):
    """Carries out a run; returns (status, whether anything was to change)."""
    changing = False
    for number, line in script.commands(lines):
        try:
            words = script.split_words(line)
            action = commands.parse(words)
            for text in action(site, all_bookings):
                print(text)
        except Refused as error:
            print("line %d: refused: %s" % (number, error))
            return 1, False
        except UsageError:
            print("line %d: not understood" % number)
            return 2, False
        changing = changing or words[0] in commands.CHANGING
    return 0, changing


def execute(argv):
    lines = action = None
    if argv[:1] == ["run"]:
        if len(argv) != 2:
            raise UsageError("wrong number of words")
        lines = script.read(argv[1])
    else:
        action = commands.parse(argv)
    site = sitefile.load()
    all_bookings = bookings.load()
    if lines is not None:
        status, changing = run_script(lines, site, all_bookings)
    else:
        try:
            for text in action(site, all_bookings):
                print(text)
        except Refused as error:
            print("refused: %s" % error)
            return 1
        status, changing = 0, argv[0] in commands.CHANGING
    if status == 0 and changing:
        bookings.save(all_bookings)
    return status


def main():
    sys.stdout.reconfigure(errors="surrogateescape")
    try:
        return execute(sys.argv[1:])
    except UsageError as error:
        print("campsite: usage error: %s" % error, file=sys.stderr)
        return 2
    except SiteError as error:
        print(error)
        return 3


if __name__ == "__main__":
    sys.exit(main())
